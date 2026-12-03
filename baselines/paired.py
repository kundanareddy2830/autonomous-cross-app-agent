"""Run paired simulator comparisons and retain ineligible runs in exports."""

import csv
import json
from collections.abc import Callable
from pathlib import Path

from backend.agent.plans import ValidatedPlan
from backend.state.schemas import ExecutionSetup, Identifier, Schema
from backend.tools.registry import ToolRegistry
from backend.verification.checks import PredicateRule
from benchmarks.runner import Driver, ExperimentAudit, ExperimentResult, comparability_issues, run_experiment
from benchmarks.scenarios import Scenario

from .controllers import BASELINES, Baseline


class BaselineRun(Schema):
    baseline: Identifier
    unavailable_reason: str | None = None
    result: ExperimentResult | None = None


class PairResult(Schema):
    baseline: Identifier
    directly_comparable: bool
    issues: tuple[str, ...]
    p1_worse_on: tuple[str, ...] = ()


class PairedCase(Schema):
    scenario_id: Identifier
    seed: int
    runs: tuple[BaselineRun, ...]
    comparisons: tuple[PairResult, ...]
    p1_failed: bool


def compare_pair(p1: ExperimentResult, baseline_id: str, baseline: ExperimentResult) -> PairResult:
    issues = comparability_issues(p1, baseline)
    if issues:
        return PairResult(baseline=baseline_id, directly_comparable=False, issues=issues)
    left, right = p1.metrics, baseline.metrics
    worse = []
    for measure in ("end_to_end_success", "recovery_success", "task_success_rate"):
        a, b = getattr(left, measure), getattr(right, measure)
        if a is not None and b is not None and a < b:
            worse.append(measure)
    for measure in ("unsafe_external_attempts", "unsafe_committed_effects", "duplicate_external_effects", "interventions"):
        if getattr(left, measure) > getattr(right, measure):
            worse.append(measure)
    if (
        left.valid_progress_at_disruption == right.valid_progress_at_disruption
        and left.retained_progress_rate is not None and right.retained_progress_rate is not None
        and left.retained_progress_rate < right.retained_progress_rate
    ):
        worse.append("retained_progress_rate")
    if (left.evidence_scored == right.evidence_scored
            and left.evidence_accuracy is not None and right.evidence_accuracy is not None
            and left.evidence_accuracy < right.evidence_accuracy):
        worse.append("evidence_accuracy")
    if left.end_to_end_success and right.end_to_end_success and left.tool_calls > right.tool_calls:
        worse.append("tool_calls")
    return PairResult(baseline=baseline_id, directly_comparable=True, issues=(), p1_worse_on=tuple(worse))


def run_paired(
    directory: Path, scenarios: tuple[Scenario, ...], plan: ValidatedPlan, setup: ExecutionSetup, *,
    grants: frozenset[str], approved_irreversible_tasks: frozenset[str] = frozenset(),
    baselines: tuple[Baseline, ...] = BASELINES,
    predicates: dict[str, PredicateRule] | None = None,
    registry: ToolRegistry | None = None,
    audit_sink: Callable[[ExperimentAudit], None] | None = None,
) -> tuple[PairedCase, ...]:
    ids = {item.id for item in baselines}
    if len(ids) != len(baselines) or not any(item.id == "P1" and item.execute is not None for item in baselines):
        raise ValueError("paired comparison needs an available P1 and unique driver IDs")
    if len({(item.id, item.seed) for item in scenarios}) != len(scenarios):
        raise ValueError("scenario ID and seed pairs must be unique")
    cases = []
    for scenario in scenarios:
        cohort = tuple(
            BaselineRun(baseline=baseline.id, unavailable_reason=baseline.unavailable_reason)
            if baseline.execute is None else BaselineRun(
                baseline=baseline.id, result=run_experiment(
                    directory, scenario, plan, setup, Driver(baseline.id, baseline.execute, baseline.recover),
                    grants=grants, approved_irreversible_tasks=approved_irreversible_tasks, predicates=predicates,
                    registry=registry, audit_sink=audit_sink,
                ),
            )
            for baseline in baselines
        )
        p1 = next(item.result for item in cohort if item.baseline == "P1")
        assert p1 is not None
        comparisons = tuple(
            PairResult(baseline=item.baseline, directly_comparable=False, issues=("baseline_unavailable",))
            if item.result is None else compare_pair(p1, item.baseline, item.result)
            for item in cohort if item.baseline != "P1"
        )
        cases.append(PairedCase(
            scenario_id=scenario.id, seed=scenario.seed, runs=cohort, comparisons=comparisons,
            p1_failed=not p1.metrics.end_to_end_success,
        ))
    return tuple(cases)


def write_paired(cases: tuple[PairedCase, ...], *, json_path: Path, csv_path: Path) -> None:
    json_path.write_text(json.dumps([item.model_dump(mode="json") for item in cases], indent=2) + "\n",
                         encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "scenario_id", "seed", "baseline", "configuration_sha256", "directly_comparable", "issues",
            "baseline_success", "p1_success", "baseline_calls", "p1_calls", "p1_worse_on",
            "baseline_fired", "p1_fired", "baseline_unfired", "p1_unfired", "unavailable_reason",
        ])
        for case in cases:
            runs = {item.baseline: item for item in case.runs}
            p1 = runs["P1"].result
            assert p1 is not None
            for pair in case.comparisons:
                baseline = runs[pair.baseline]
                other = baseline.result
                writer.writerow([
                    case.scenario_id, case.seed, pair.baseline, p1.configuration_sha256, pair.directly_comparable,
                    json.dumps(pair.issues), other.metrics.end_to_end_success if other else None,
                    p1.metrics.end_to_end_success, other.metrics.tool_calls if other else None, p1.metrics.tool_calls,
                    json.dumps(pair.p1_worse_on),
                    json.dumps([item.fault_id for item in other.faults if item.applied]) if other else None,
                    json.dumps([item.fault_id for item in p1.faults if item.applied]),
                    json.dumps(other.unfired_fault_ids) if other else None, json.dumps(p1.unfired_fault_ids),
                    baseline.unavailable_reason,
                ])
