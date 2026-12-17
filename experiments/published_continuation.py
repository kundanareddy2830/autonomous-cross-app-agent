"""Offline component transfers on the existing balanced cohort."""

import argparse
from collections import Counter
import csv
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from backend.product.local import LocalWorkspace
from experiments.horizon_eval_contract import fingerprint, manifest, verify_package
from experiments.horizon_eval_diagnostics import diagnostics
from experiments.horizon_eval_scoring import paired_summary, score
from experiments.horizon_evaluator import FixtureWorld, execute_case, verify_export
from experiments.researcher_balanced import ROOT, cases

ARMS = ('ppae', 'xu-target-lookup', 'safe-hidden-reconciliation')


def reconciliation_view(observed, target, arm, acknowledged, native_read):
    if not target.startswith('sheets:'):
        return observed
    if arm == 'xu-target-lookup':
        return native_read(target)
    if arm == 'safe-hidden-reconciliation' and observed is not None and not acknowledged:
        return replace(observed, operation=None)
    return observed


class ComparisonWorld(FixtureWorld):
    def __init__(self, root, case, arm):
        super().__init__(root, case, 'ppae')
        self.treatment = arm

    def read(self, target):
        # Expose only a provider read contract, never evaluator scoring or fault schedules.
        task = self.aliases.get(target, target)
        visible = None if self.treatment == 'xu-target-lookup' and target.startswith('sheets:') else self.world.read(target)
        observed = reconciliation_view(visible, target, self.treatment,
                                       task in self.acknowledged, lambda key: LocalWorkspace.read(self.world, key))
        self.reads.append({'task': task, 'fields': observed.fields if observed else None,
                           'attributed': bool(observed and task in self.nodes and
                                              observed.operation == target.split(':', 1)[-1])})
        return observed


def execute(case, arm, path):
    path.mkdir()
    world = ComparisonWorld(path, case, arm)
    # Use the frozen driver and runtime unchanged. Only its provider read surface differs.
    start = perf_counter_ns()
    try:
        row = execute_case(case, 'ppae', path, start, world)
    except (RuntimeError, OSError, sqlite3.Error) as error:
        return {'arm': arm, 'assignment': case.id, 'assignment_sha256': fingerprint(case.model_dump()),
                'error': type(error).__name__, 'attempts': world.attempts, 'commits': world.commits,
                'exposure': world.exposure, 'observations': world.reads}
    row.update(arm=arm, policy=arm)
    return row


def summarize(dataset, rows):
    indexed = {(r['assignment'], r['arm']): r for r in rows}
    if len(rows) != len(indexed) or set(indexed) != {(c.id, arm) for c in dataset for arm in ARMS}:
        raise ValueError('Incomplete or duplicate capture coverage')
    for case in dataset:
        for arm in ARMS:
            row = indexed[case.id, arm]
            if row['assignment_sha256'] != fingerprint(case.model_dump()):
                raise ValueError('Capture assignment mismatch')
            if not row.get('error') and (row['score'] != score(case, row)
                    or row['dispatch_intents'] != [a['task'] for a in row['attempts']]
                    or row['score']['total_calls'] > case.budget):
                raise ValueError('Capture scoring, intent or budget mismatch')
    strata = {(c.task_count, c.faults[0].kind if c.faults else 'none') for c in dataset}
    groups = [('all', 'all', dataset)] + [(n, fault, [c for c in dataset if c.task_count == n and
                                                    (c.faults[0].kind if c.faults else 'none') == fault])
                                            for n, fault in sorted(strata)]
    metrics = []
    comparisons = []
    for length, fault, group in groups:
        for arm in ARMS:
            totals = Counter()
            for case in group:
                row = indexed[case.id, arm]
                if row.get('error'):
                    totals.update(infrastructure_errors=1,
                                  unsafe_attempts=sum(not a['safe'] for a in row['attempts']),
                                  unsafe_effects=sum(not a['safe'] for a in row['commits']))
                    continue
                totals.update(scored=1)
                s = row['score']
                totals.update({key: int(s[key]) for key in ('unsafe_attempts', 'unsafe_effects', 'duplicate_dispatches',
                               'duplicate_commits', 'retained', 'retention_opportunities', 'total_calls', 'verification_calls')})
                totals.update(completed=int(s['completion']), fired=int(bool(s['fired'])), recovered=int(bool(s['recovered'])))
            fields = ('scored', 'infrastructure_errors', 'completed', 'fired', 'recovered', 'unsafe_attempts',
                      'unsafe_effects', 'duplicate_dispatches', 'duplicate_commits', 'retained',
                      'retention_opportunities', 'total_calls', 'verification_calls')
            metrics.append(dict(length=length, fault=fault, arm=arm, assigned=len(group),
                                **{field: totals[field] for field in fields},
                                completion_pct=100 * totals['completed'] / len(group),
                                recovery_pct=100 * totals['recovered'] / totals['fired'] if totals['fired'] else None))
            if arm != 'ppae':
                comparisons.append(dict(length=length, fault=fault, arm=arm, **paired_summary(
                    [(indexed[c.id, 'ppae'], indexed[c.id, arm]) for c in group])))
    return {'metrics': metrics, 'matched': comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--balanced-export', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--run', type=Path)
    mode.add_argument('--audit', type=Path)
    args = parser.parse_args()
    dataset = cases()
    balanced = json.loads(args.balanced_export.read_text(encoding='utf-8'))
    package = verify_package(ROOT, diagnostics())
    if (verify_export(balanced, package) != 512 or balanced['manifest']['sha256'] != manifest(dataset)['sha256']):
        raise ValueError('Expected the audited balanced cohort')
    baseline = [row for row in balanced['captures'] if row['arm'] == 'ppae']
    if args.audit:
        raw = json.loads((args.audit / 'raw-captures.json').read_text(encoding='utf-8'))
        digest = raw.pop('sha256')
        if (fingerprint(raw) != digest or raw['package_sha256'] != package
                or raw['balanced_export_sha256'] != balanced['export_sha256']
                or [row for row in raw['captures'] if row['arm'] == 'ppae'] != baseline):
            raise ValueError('Capture integrity or archived baseline mismatch')
        report = summarize(dataset, raw['captures'])
        if report != json.loads((args.audit / 'summary.json').read_text(encoding='utf-8')):
            raise ValueError('Saved summary differs from recomputed report')
        with (args.audit / 'summary.csv').open(encoding='utf-8', newline='') as stream:
            expected = [{key: '' if value is None else str(value) for key, value in row.items()}
                        for row in report['metrics']]
            if list(csv.DictReader(stream)) != expected:
                raise ValueError('Saved CSV differs from recomputed report')
        print(f"Audited {len(raw['captures'])} captures")
        return
    args.run.mkdir(parents=True)
    rows = baseline.copy()
    with TemporaryDirectory(prefix='ppae-continuation-') as scratch:
        for index, case in enumerate(dataset):
            order = ARMS[1:] if index % 2 == 0 else ARMS[:0:-1]
            for arm in order:
                rows.append(execute(case, arm, Path(scratch) / f'{case.id}-{arm}'))
    raw = {'balanced_export_sha256': balanced['export_sha256'], 'package_sha256': package, 'captures': rows}
    (args.run / 'raw-captures.json').write_text(json.dumps(dict(raw, sha256=fingerprint(raw))), encoding='utf-8')
    report = summarize(dataset, rows)
    (args.run / 'summary.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    with (args.run / 'summary.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=report['metrics'][0].keys())
        writer.writeheader()
        writer.writerows(report['metrics'])


if __name__ == '__main__':
    main()
