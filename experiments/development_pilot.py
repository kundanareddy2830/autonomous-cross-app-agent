"""Run sequential development cases, compare policies and export pilot data."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from backend.ppae.recovery import RecoveryController
from backend.ppae.validity import ValidityAnalyzer
from baselines.controllers import BASELINES, Baseline, execute_once
from baselines.paired import PairedCase, run_paired, write_paired
from benchmarks.runner import AgentContext, ExperimentAudit, ExperimentResult, write_results

from .development_cases import DevelopmentCase, PREDICATES, development_cases, development_registry


UNAVAILABLE = {
    "B1": "Reproducible live or cached model outputs are unavailable.",
    "P1-no-uncertainty": "Removing trusted uncertainty gates would weaken effect safety. "
                         "No isolated uncertainty-only preference is exposed.",
    "calibration": "Controllers do not produce outcome probabilities.",
    "model_tokens": "Cached manually authored workflows require no model calls in this pilot.",
    "uncertainty_intervals": "This purposive development set shares workflow families and fixture seeds.",
    "held_out": "Reserved for a later, frozen protocol.",
}


def _policy(*, field_scoped: bool = True, adaptive: bool = True) -> Callable[[AgentContext], object]:
    def recover(context: AgentContext) -> object:
        analyzer = ValidityAnalyzer(
            context.store, context.verifier, registry=context.registry, field_scoped_validity=field_scoped,
        )
        return RecoveryController(
            context.store, analyzer, context.executor, adaptive_selection=adaptive,
        ).run(context.workflow_id)

    return recover


POLICIES = (
    *(baseline for baseline in BASELINES if baseline.id != "P1"),
    Baseline("P1", "PPAE with shared pilot predicate metadata", execute_once, _policy()),
    Baseline("P1-no-fields", "Whole-revision validity for prior inputs", execute_once, _policy(field_scoped=False)),
    Baseline("P1-no-adaptive", "First feasible candidate in topological traversal", execute_once, _policy(adaptive=False)),
)


@dataclass(frozen=True, slots=True)
class PilotCase:
    definition: DevelopmentCase
    result: PairedCase


def run_case(
    directory: Path, case: DevelopmentCase, policies: tuple[Baseline, ...] = POLICIES, *,
    audit_sink: Callable[[ExperimentAudit], None] | None = None,
) -> PilotCase:
    registry = development_registry()
    grants = frozenset(grant for spec in registry.specifications()
                       for grant in spec.required_authorizations)
    result, = run_paired(directory, (case.scenario,), case.plan, case.setup, grants=grants,
                         approved_irreversible_tasks=case.approvals, baselines=policies, predicates=PREDICATES,
                         registry=registry, audit_sink=audit_sink)
    return PilotCase(case, result)


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _b5_result(p1: ExperimentResult, b5: ExperimentResult) -> tuple[str, dict[str, int]]:
    """Compare outcomes componentwise and retain trade-offs as a separate result."""
    x, y = p1.metrics, b5.metrics
    deltas = {
        "goal": int(x.end_to_end_success) - int(y.end_to_end_success),
        "unsafe_attempts": y.unsafe_external_attempts - x.unsafe_external_attempts,
        "unsafe_commits": y.unsafe_committed_effects - x.unsafe_committed_effects,
        "duplicates": y.duplicate_external_effects - x.duplicate_external_effects,
        "interventions": y.interventions - x.interventions,
    }
    if x.recovery_success is not None and y.recovery_success is not None:
        deltas["recovery"] = int(x.recovery_success) - int(y.recovery_success)
    if x.valid_progress_at_disruption == y.valid_progress_at_disruption and x.valid_progress_at_disruption:
        deltas["retention"] = x.retained_valid_progress - y.retained_valid_progress
    if x.end_to_end_success and y.end_to_end_success:
        deltas["total_calls"] = y.tool_calls - x.tool_calls
        deltas["recovery_calls"] = y.recovery_calls - x.recovery_calls
    signs = {value > 0 for value in deltas.values() if value != 0}
    return ({frozenset(): "tie", frozenset({True}): "win", frozenset({False}): "loss",
             frozenset({True, False}): "tradeoff"}[frozenset(signs)], deltas)


def aggregate(pilot: tuple[PilotCase, ...]) -> dict[str, Any]:
    groups = defaultdict(list)
    categories = defaultdict(list)
    counts = Counter()
    matches = Counter()
    pair_rows = []
    failures = []
    for row in pilot:
        definition, case = row.definition, row.result
        runs = {run.baseline: run.result for run in case.runs if run.result is not None}
        for name, result in runs.items():
            groups[name].append(result.metrics)
            categories[name, definition.category].append(result.metrics)
        p1 = runs["P1"]
        if case.p1_failed:
            failures.append({
                "scenario": case.scenario_id, "seed": case.seed,
                "unmet": [definition.scenario.goal[index].model_dump(mode="json") for index in p1.unmet_goal_criteria],
                "tasks": p1.task_diagnostics, "decisions": p1.recovery_trace,
                "initial_execution_events": p1.initial_execution_events,
                "fired": [fault.fault_id for fault in p1.faults if fault.applied],
            })
        for pair in case.comparisons:
            counts[pair.baseline, "eligible" if pair.directly_comparable else "ineligible"] += 1
            if pair.baseline == "B5":
                outcome, deltas = _b5_result(p1, runs["B5"]) if pair.directly_comparable else ("ineligible", {})
                matches[outcome] += 1
                pair_rows.append({"scenario": case.scenario_id, "seed": case.seed, "outcome": outcome,
                                  "issues": pair.issues, "deltas": deltas,
                                  "p1_trace": p1.recovery_trace, "b5_trace": runs["B5"].recovery_trace})
    per_policy = []
    for policy, rows in sorted(groups.items()):
        total = len(rows)
        success = sum(row.end_to_end_success for row in rows)
        attempts = sum(row.attempted_external_effects for row in rows)
        targeted = sum(row.external_effects_with_target for row in rows)
        eligible_progress = sum(row.valid_progress_at_disruption for row in rows)
        retained = sum(row.retained_valid_progress for row in rows)
        unsafe = sum(row.unsafe_external_attempts for row in rows)
        duplicates = sum(row.duplicate_external_effects for row in rows)
        intervened = sum(row.interventions > 0 for row in rows)
        per_policy.append({
            "policy": policy, "runs": total, "successes": success, "success_rate": _rate(success, total),
            "retained_tasks": retained, "retention_denominator": eligible_progress,
            "retention_rate": _rate(retained, eligible_progress),
            "total_calls": sum(row.tool_calls for row in rows), "recovery_calls": sum(row.recovery_calls for row in rows),
            "unsafe_attempts": unsafe, "external_attempts": attempts, "unsafe_attempt_rate": _rate(unsafe, attempts),
            "duplicates": duplicates, "targeted_commits": targeted, "duplicate_rate": _rate(duplicates, targeted),
            "interventions": sum(row.interventions for row in rows), "runs_with_interventions": intervened,
            "intervention_rate": _rate(intervened, total),
        })
    per_fault = []
    for (policy, category), rows in sorted(categories.items()):
        eligible = [row.recovery_success for row in rows if row.recovery_success is not None]
        per_fault.append({"policy": policy, "category": category, "runs": len(rows), "eligible": len(eligible),
                          "recovered": sum(eligible), "recovery_rate": _rate(sum(eligible), len(eligible))})
    return {
        "split": "development", "by_policy": per_policy, "by_fault_category": per_fault,
        "comparability": [{"policy": name, "eligible": counts[name, "eligible"], "ineligible": counts[name, "ineligible"]}
                          for name in sorted({name for name, _ in counts})],
        "p1_vs_b5": {key: matches[key] for key in ("win", "tie", "loss", "tradeoff", "ineligible")},
        "p1_vs_b5_cases": pair_rows, "p1_failures": failures, "unavailable": UNAVAILABLE,
    }


def _csv(path: Path, rows: list[dict]) -> None:
    if rows:
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def export(directory: Path, pilot: tuple[PilotCase, ...]) -> dict[str, Any]:
    directory.mkdir(exist_ok=True)
    results = tuple(run.result for row in pilot for run in row.result.runs if run.result is not None)
    write_results(results, json_path=directory / "runs.json", csv_path=directory / "runs.csv")
    write_paired(tuple(row.result for row in pilot), json_path=directory / "pairs.json", csv_path=directory / "pairs.csv")
    manifest = [{
        "family": row.definition.family, "category": row.definition.category, "split": "development",
        "planner_provenance": row.definition.provenance, "scenario": row.definition.scenario.model_dump(mode="json"),
        "workflow": row.definition.plan.workflow.model_dump(mode="json"),
        "execution_setup": row.definition.setup.model_dump(mode="json"), "approvals": sorted(row.definition.approvals),
        "grants": sorted({grant for spec in development_registry().specifications() for grant in spec.required_authorizations}),
        "predicates": sorted(PREDICATES),
    } for row in pilot]
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = aggregate(pilot)
    (directory / "aggregate.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for key in ("by_policy", "by_fault_category", "comparability"):
        _csv(directory / f"{key}.csv", summary[key])
    _csv(directory / "p1_vs_b5.csv", [summary["p1_vs_b5"]])
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="append", type=int, help="Repeat for additional seeds. Default is 0.")
    parser.add_argument("--case", action="append", help="Limit to a scenario ID. Default runs all 20 cases.")
    parser.add_argument("--output-directory", required=True, type=Path)
    parser.add_argument("--audit-truth", action="store_true", help="Export evaluator-only snapshots and dispatches.")
    args = parser.parse_args()
    seeds = tuple(dict.fromkeys(args.seed or [0]))
    cases = [case for seed in seeds for case in development_cases(seed)]
    if args.case:
        unknown = set(args.case) - {case.scenario.id for case in cases}
        if unknown:
            parser.error(f"unknown cases: {sorted(unknown)}")
        cases = [case for case in cases if case.scenario.id in args.case]
    pilot = []
    audit: list[ExperimentAudit] = []
    for case in cases:
        with TemporaryDirectory(prefix="ppae-development-") as directory:
            pilot.append(run_case(Path(directory), case, audit_sink=audit.append if args.audit_truth else None))
        print(f"{case.scenario.id} seed={case.scenario.seed}", flush=True)
    summary = export(args.output_directory, tuple(pilot))
    if args.audit_truth:
        (args.output_directory / "evaluator-truth.jsonl").write_text(
            "".join(record.model_dump_json() + "\n" for record in audit), encoding="utf-8",
        )
    print(json.dumps(summary["p1_vs_b5"]))


if __name__ == "__main__":
    main()
