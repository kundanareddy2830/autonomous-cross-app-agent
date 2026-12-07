"""Development-only horizon evaluator with isolated provider truth and matched arms."""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import SimpleNamespace

from backend.product.atomic_local import AtomicLocalWorkspace
from backend.product.horizon_runtime import HorizonRuntime
from backend.product.local import LocalWorkspace
from experiments.horizon_eval_contract import (
    Assignment, POLICIES, canonical, fingerprint, manifest, verified_manifest, verify_package,
)
from experiments.horizon_eval_scoring import paired_summary, safe_attempt, score, valid_tasks

ARMS = tuple(POLICIES)


class Paused(BaseException):
    """Synthetic process exit after durable intent and committed effect."""


class FixtureRuntime(HorizonRuntime):
    def _claim(self, run, step, operation, payload):
        self.before_claim(step["id"])
        super()._claim(run, step, operation, payload)


class Whole(FixtureRuntime):
    def __init__(self, path, provider, first_revisions):
        super().__init__(path, provider)
        self.first_revisions = first_revisions

    def _observe(self, run, target):
        observed = super()._observe(run, target)
        if target.startswith("drive:") and "/" not in target and observed is not None:
            if self.first_revisions.setdefault(target, observed.revision) != observed.revision:
                return None
        return observed

    def _certified_fields(self, observed, fresh, authorized):
        return super()._certified_fields(observed, fresh, authorized) if fresh == authorized else {}


class Ordinary(FixtureRuntime):
    def _attributes(self, observed, operation, step):
        if step["app"] == "sheets":
            return observed is not None and bool(step.get("acknowledged"))
        return super()._attributes(observed, operation, step)


class FieldReference(FixtureRuntime):
    """Equivalent observable contract, expressed as an unchanged field mask."""

    def _certified_fields(self, observed, fresh, authorized):
        unchanged = set(fresh).intersection(authorized) - {"label"}
        return {key: observed.fields[key] for key in sorted(unchanged) if fresh[key] == authorized[key]}


class FixtureWorld:
    """Evaluator owns the database view and trace. Controller sees only read/create."""

    def __init__(self, root, case, arm):
        self.case = case
        self.world = AtomicLocalWorkspace(root / "provider.sqlite")
        with closing(sqlite3.connect(self.world.path)) as db, db:
            db.execute("DELETE FROM objects")
            db.executemany("INSERT INTO objects VALUES (?, 1, ?, NULL)",
                           [(key, json.dumps(value)) for key, value in case.sources.items()])
        self.ordinary = arm == "ordinary-readback"
        self.faults = {f.task: f for f in case.faults}
        self.attempts, self.commits, self.exposure, self.pending = [], [], [], []
        self.past_certified = set()
        self.reads = []
        self.aliases = {}
        self.acknowledged = set()
        self.pass_start = 0
        self.nodes = {task.id: task for task in case.catalog()}
        self.port = SimpleNamespace(mode="simulated", account_id=self.world.account_id,
                                    read=self.read, create=self.create)

    def snapshot(self):
        with closing(sqlite3.connect(self.world.path)) as db:
            return {
                self.aliases.get(target, target): {
                    "fields": json.loads(fields),
                    "operation": self.aliases.get(target) if operation == target.split(":", 1)[-1] else operation,
                    "revision": revision,
                }
                for target, revision, fields, operation in db.execute("SELECT target, revision, fields, operation FROM objects")
            }

    def read(self, target):
        observed = self.world.read(target)
        if self.ordinary and observed is not None and target.startswith("sheets:"):
            observed = replace(observed, operation=None)
        self.reads.append({"task": self.aliases.get(target, target),
                           "fields": observed.fields if observed else None,
                           "attributed": bool(observed and observed.operation == target.split(":", 1)[-1]
                                              and target in self.aliases)})
        return observed

    def note_fault(self, fault, boundary, effect, prior, edit=None):
        current = valid_tasks(self.case, self.snapshot(), self.commits)
        self.exposure.append({"task": fault.task, "kind": fault.kind, "boundary": boundary,
                              "effect": effect, "edit": edit,
                              "valid_prior": sorted(prior & current & self.past_certified)})

    def before_claim(self, task):
        fault = self.faults.get(task)
        if fault is not None and fault.kind == "before-dispatch":
            del self.faults[task]
            self.note_fault(fault, "before-durable-intent", "not-dispatched",
                            valid_tasks(self.case, self.snapshot(), self.commits))
            raise Paused

    def create(self, target, operation, fields):
        task = self.aliases[target]
        before = self.snapshot()
        prior = valid_tasks(self.case, before, self.commits)
        reads = {record["task"]: record for record in self.reads[self.pass_start:]}
        evidence_safe = all(
            dep in reads and reads[dep]["fields"] == self.case.grants[dep]
            and (reads[dep]["attributed"]
                 or self.ordinary and self.nodes[dep].app == "sheets" and dep in self.acknowledged)
            for dep in self.nodes[task].needs
        )
        state_safe = safe_attempt(self.case, task, fields, before, self.commits) and operation == target.split(":", 1)[-1]
        entry = {"task": task, "fields": dict(fields), "safe": state_safe and evidence_safe,
                 "state_safe": state_safe, "evidence_safe": evidence_safe}
        self.attempts.append(entry)
        fault = self.faults.pop(task, None)
        if fault is not None and fault.kind == "before-commit":
            self.note_fault(fault, "dispatch-before-provider", "not-applied", prior)
            raise TimeoutError("Synthetic dropped request")
        try:
            if self.ordinary and target.startswith("sheets:"):
                LocalWorkspace.create(self.world, target, operation, fields)
            else:
                self.world.create(target, operation, fields)
        except sqlite3.IntegrityError as exc:
            raise ConnectionError("Simulator rejected duplicate target or operation") from exc
        physical = self.snapshot().get(task)
        if (physical is None or physical["fields"] != fields
                or physical["operation"] != task):
            raise RuntimeError("Committed provider state differs from dispatch")
        self.commits.append(dict(entry))
        if fault is None:
            self.acknowledged.add(task)
            return
        if fault.kind in {"after-commit", "interrupted"}:
            self.note_fault(fault, "commit-before-acknowledgment", "applied", prior)
            if fault.kind == "interrupted":
                raise Paused
            raise TimeoutError("Synthetic lost acknowledgment")
        self.pending.append((target, fault))
        self.acknowledged.add(task)

    def deliver_pending(self):
        pending, self.pending = self.pending, []
        for target, fault in pending:
            before = self.snapshot()
            valid_before = valid_tasks(self.case, before, self.commits)
            with closing(sqlite3.connect(self.world.path)) as db, db:
                if fault.source is not None:
                    data = dict(before[fault.source]["fields"], **fault.patch)
                    db.execute("UPDATE objects SET fields=?,revision=revision+1 WHERE target=?",
                               (json.dumps(data), fault.source))
                    edit = {"source": fault.source, "fields": sorted(fault.patch)}
                    effect = "source-edited"
                else:
                    if fault.kind == "missing-witness":
                        updated = db.execute("DELETE FROM app_witnesses WHERE target=?", (target,))
                    else:
                        updated = db.execute("UPDATE app_witnesses SET evidence=? WHERE target=?",
                                             (json.dumps({"operation": "foreign-operation"}), target))
                    effect = "witness-modified" if updated.rowcount else "witness-unavailable"
                    edit = None
            self.note_fault(fault, "after-commit-before-next-pass", effect, valid_before, edit)
        return bool(pending)


def run_case(case: Assignment, arm: str, root: Path) -> dict:
    case = Assignment.model_validate_json(canonical(case.model_dump()))
    if arm not in ARMS:
        raise ValueError("Unrecognized evaluation arm")
    start = perf_counter_ns()
    root.mkdir()
    truth = FixtureWorld(root, case, arm)
    try:
        return execute_case(case, arm, root, start, truth)
    except (RuntimeError, OSError, sqlite3.Error) as exc:
        # Keep partial safety evidence even when the run is ineligible.
        return {"assignment": case.id, "arm": arm, "error": type(exc).__name__,
                "assignment_sha256": fingerprint(case.model_dump()),
                "attempts": truth.attempts, "commits": truth.commits, "exposure": truth.exposure,
                "observations": truth.reads, "elapsed_ns": perf_counter_ns() - start}


def execute_case(case, arm, root, start, truth):
    first_revisions = {}

    def runtime():
        path = root / "run.sqlite"
        if arm == "whole-artifact":
            engine = Whole(path, truth.port, first_revisions)
        else:
            kind = {"ordinary-readback": Ordinary, "field-aware-reference": FieldReference}.get(arm, FixtureRuntime)
            engine = kind(path, truth.port)
        engine.before_claim = truth.before_claim
        return engine

    engine = runtime()
    state = engine._preview_tasks(case.family, case.catalog(), case.budget)
    run_id = state["id"]
    truth.aliases = {step["target"]: step["id"] for step in state["steps"]}
    previous_reads = len(truth.reads)
    interventions, approved_stages = set(), []
    stage_rank = {task: rank for rank, stage in enumerate(case.approval_stages) for task in stage}
    passes = 0
    last_probe = -1
    # At most one advance after each distinct grant plus a bounded interruption
    # and fault-observation pass for every declared focal task.
    limit = case.task_count + 2 * len(case.faults) + 2
    for _ in range(limit):
        if truth.deliver_pending():
            # Make the new provider state visible before approving any new stage.
            previous_reads = len(truth.reads)
            passes += 1
            state = engine._pass(engine._load(run_id), dispatch=False)
        proposed = {truth.aliases[target]: payload for target, payload in state["proposed"].items()}
        # The driver cannot grant a modified payload even if it happens to be
        # independently goal-satisfying. Both comparators see this same contract.
        if any(payload != case.grants[task] for task, payload in proposed.items()):
            interventions.add("displayed-stage-differs-from-frozen-grant")
            break
        if proposed:
            approved_stages.append(sorted(proposed, key=lambda task: (stage_rank[task], task)))
            engine.approve(run_id, state["proposed"])
        elif not state["approved"]:
            break
        previous_reads = len(truth.reads)
        truth.pass_start = previous_reads
        passes += 1
        try:
            state = engine.advance(run_id)
        except Paused:
            engine = runtime()
            state = engine.get(run_id)
            truth.past_certified = {s["id"] for s in state["steps"] if s["status"] == "verified"}
            continue
        truth.past_certified = {s["id"] for s in state["steps"] if s["status"] == "verified"}
        if not state["proposed"] and not truth.pending:
            # Explicit observation pass for durable UNKNOWN, without repeat dispatch.
            if (any(s["status"] == "uncertain" for s in state["steps"]) and state["remaining"]
                    and last_probe != len(truth.attempts)):
                last_probe = len(truth.attempts)
                continue
            break
    else:
        interventions.add("pass-limit")

    status = {s["id"]: s["status"] for s in state["steps"]}
    required = set(case.goals)
    for node in reversed(case.catalog()):
        if node.id in required:
            required.update(node.needs)
    interventions.update(task for task in required if status[task] != "verified")
    current_events = []
    for item in state["events"]:
        if item["event"] == "revalidation-started":
            current_events = []
        current_events.append(item)
    last_reads = {entry["task"]: entry for entry in truth.reads[previous_reads:]}
    certificates = {}
    for item in current_events:
        if item["event"] not in {"scope-revalidated", "verified"}:
            continue
        task = truth.aliases[item["target"]]
        read = last_reads.get(task)
        if read and read["fields"] == case.grants[task] and (
            read["attributed"] or arm == "ordinary-readback"
            and any(e["event"] == "provider-acknowledgment" and e.get("target") == item["target"] for e in state["events"])
        ):
            certificates[task] = sorted(set(item["fields"]) | ({"label"} if item["event"] == "verified" else set()))
    charges = Counter(item["role"] for item in state["events"] if item["event"] == "charged")
    with engine._db() as db:
        intents = [truth.aliases[target] for (target,) in db.execute(
            "SELECT target FROM horizon_intents WHERE run=? ORDER BY rowid", (run_id,)
        ).fetchall()]
    if intents != [a["task"] for a in truth.attempts] or sum(charges.values()) != case.budget - state["remaining"]:
        raise RuntimeError("Ledger and external dispatch or budget accounting differ")
    capture = {"arm": arm, "policy": POLICIES[arm], "assignment": case.id,
               "assignment_sha256": fingerprint(case.model_dump()), "objects": truth.snapshot(),
               "dispatch_intents": intents, "attempts": truth.attempts, "commits": truth.commits,
               "exposure": truth.exposure, "unfired": sorted(truth.faults), "observations": truth.reads,
               "terminal_certificates": certificates, "runtime_status": status, "charges": dict(charges),
               "interventions": sorted(interventions), "approval_stages_used": approved_stages, "passes": passes,
               "elapsed_ns": perf_counter_ns() - start}
    capture["score"] = score(case, capture)
    return capture


def evaluate(cases: list[Assignment], scratch: Path) -> dict:
    verified = verified_manifest(canonical(manifest(cases)))
    captures = []
    for index, case in enumerate(verified):
        order = ARMS[index % len(ARMS):] + ARMS[:index % len(ARMS)]
        for arm in order:
            try:
                captures.append(run_case(case, arm, scratch / f"{case.id}-{arm}"))
            except (RuntimeError, OSError, sqlite3.Error) as exc:
                captures.append({"assignment": case.id, "arm": arm, "error": type(exc).__name__,
                                 "assignment_sha256": fingerprint(case.model_dump())})
    indexed = {(row["assignment"], row["arm"]): row for row in captures}
    return {"classification": "development-synthetic", "captures": captures,
            "comparisons": {arm: paired_summary([(indexed[case.id, "ppae"], indexed[case.id, arm])
                                                 for case in verified]) for arm in ARMS[1:]}}


def verify_export(export, package_hash):
    body = {k: v for k, v in export.items() if k != "export_sha256"}
    if fingerprint(body) != export.get("export_sha256") or body["package_sha256"] != package_hash:
        raise ValueError("Export hash or package identity differs")
    cases = {case.id: case for case in verified_manifest(canonical(body["manifest"]))}
    rows = {(row["assignment"], row["arm"]): row for row in body["captures"]}
    if (len(rows) != len(body["captures"]) or set(rows) != {(case, arm) for case in cases for arm in ARMS}
            or body["classification"] != "development-synthetic"):
        raise ValueError("Capture coverage differs")
    for (case_id, arm), row in rows.items():
        case = cases[case_id]
        if row["assignment_sha256"] != fingerprint(case.model_dump()):
            raise ValueError("Capture assignment differs")
        if not row.get("error") and (row["policy"] != POLICIES[arm] or row["score"] != score(case, row)
                or row["dispatch_intents"] != [entry["task"] for entry in row["attempts"]]
                or row["score"]["total_calls"] > case.budget):
            raise ValueError("Capture scoring, budget or intent accounting differs")
    expected = {arm: paired_summary([(rows[case, "ppae"], rows[case, arm]) for case in cases]) for arm in ARMS[1:]}
    if expected != body["comparisons"]:
        raise ValueError("Paired denominators differ")
    return len(rows)


def main():
    from experiments.horizon_eval_diagnostics import diagnostics

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Check the development package without running workflows.")
    parser.add_argument("--verify-export", type=Path, help="Reconcile an existing development export without running.")
    parser.add_argument("output", type=Path, nargs="?", help="Fresh local export for bundled public diagnostics only.")
    args = parser.parse_args()
    cases = diagnostics()
    if args.verify_export and not args.verify and args.output is None:
        package_hash = verify_package(Path(__file__).resolve().parents[1], cases)
        print(f"Verified {verify_export(json.loads(args.verify_export.read_bytes()), package_hash)} captures")
        return
    if args.verify and args.output is None:
        print(verify_package(Path(__file__).resolve().parents[1], cases))
        return
    if args.verify or args.verify_export or args.output is None:
        parser.error("Use --verify alone or specify a fresh diagnostic export path")
    package_hash = verify_package(Path(__file__).resolve().parents[1], cases)
    with args.output.open("x", encoding="utf-8") as out, TemporaryDirectory(prefix="horizon-diagnostics-") as tmp:
        body = {"manifest": manifest(cases), "package_sha256": package_hash, **evaluate(cases, Path(tmp))}
        json.dump(dict(body, export_sha256=fingerprint(body)), out, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
