"""Evaluator-only scoring, pair eligibility, and descriptive held-out analysis."""

from collections import Counter
from collections.abc import Iterable

from backend.state.schemas import OperationIdentity, Schema
from benchmarks.evaluator import Snapshot, satisfies
from benchmarks.runner import ExperimentAudit, ExperimentResult, comparability_issues
from experiments.heldout_cases import HeldOutCase
from experiments.heldout_manifest import FrozenWorkflow, canonical, checksum
from experiments.heldout_validation import require, satisfies_commit_criteria

PAIR_POLICIES = ("P1", "B5")


class CapturedRun(Schema):
    evaluator: ExperimentAudit
    result: ExperimentResult
    initial: Snapshot
    recovery_boundary_dispatches: tuple[OperationIdentity, ...]


class ScoredRun(Schema):
    capture: CapturedRun
    initial_sha256: str
    artifact_goal_met: bool
    required_commit_counts: dict[str, int]
    commit_criteria_met: bool
    final_goal_met: bool
    recovery_success: bool | None
    fault_exposure: str


class Pair(Schema):
    workflow_id: str
    seed: int
    family: str
    category: str
    workflow_sha256: str
    state: str
    reasons: tuple[str, ...]
    scheduled_faults: tuple[str, ...]
    p1: ScoredRun | None = None
    b5: ScoredRun | None = None


def _dispatch_index(operations: Iterable[OperationIdentity], label: str) -> dict[tuple[str, str, int], OperationIdentity]:
    indexed = {}
    for operation in operations:
        key = _dispatch_key(operation)
        require(key not in indexed, f"duplicate {label} dispatch identity")
        indexed[key] = operation
    return indexed


def _dispatch_key(operation: OperationIdentity) -> tuple[str, str, int]:
    return operation.workflow_id, operation.logical_operation_id, operation.attempt


def score_run(case: HeldOutCase, run: CapturedRun) -> ScoredRun:
    result, audit = run.result, run.evaluator
    require((result.scenario_id, result.seed, result.driver) == (audit.scenario_id, audit.seed, audit.driver)
            and (result.scenario_id, result.seed) == (case.scenario.id, case.scenario.seed),
            "evaluator trace identity mismatch")
    require(result.metrics.tool_calls == len(audit.dispatches)
            and result.metrics.tool_calls <= case.plan["budget"]["max_tool_calls"],
            "evaluator trace and durable tool-call budget disagree")
    # History is sorted by durable key on each read. Appending dispatches can
    # interleave the final enumeration without changing boundary membership.
    durable = _dispatch_index((row.operation for row in audit.dispatches), "final")
    before = _dispatch_index(run.recovery_boundary_dispatches, "pre-recovery")
    require(all(durable.get(key) == operation for key, operation in before.items()),
            "pre-recovery dispatch identity does not match final durable history")
    require(not any(effect.operation is not None and durable.get(_dispatch_key(effect.operation)) != effect.operation
                    for effect in result.effects),
            "effect recorded without a durable dispatch")
    scheduled = {fault.id for fault in case.scenario.faults}
    fired = {fault.fault_id for fault in result.faults if fault.applied}
    require(fired <= scheduled and set(result.unfired_fault_ids) == scheduled - fired,
            "fault evidence is inconsistent with the schedule")
    goal = satisfies(audit.final, case.scenario.goal)
    counts = Counter(effect.target for effect in result.effects if effect.committed)
    commits = satisfies_commit_criteria(case, result.effects)
    recovered = None
    applied_before_recovery = any(
        fault.applied and fault.fault_id in scheduled and (
            before.get(_dispatch_key(fault.operation)) == fault.operation if fault.operation is not None else
            fault.checkpoint in {"before_execution", "after_execution", "before_recovery"}
        )
        for fault in result.faults
    )
    if applied_before_recovery and audit.pre_recovery is not None:
        pre_effects = tuple(effect for effect in result.effects if effect.operation is not None
                            and before.get(_dispatch_key(effect.operation)) == effect.operation)
        if not (satisfies(audit.pre_recovery, case.scenario.goal) and satisfies_commit_criteria(case, pre_effects)):
            recovered = goal and commits
    return ScoredRun(
        capture=run, initial_sha256=checksum(canonical(run.initial)), artifact_goal_met=goal,
        required_commit_counts={target: counts[target] for target in case.required_single_commits},
        commit_criteria_met=commits, final_goal_met=goal and commits, recovery_success=recovered,
        fault_exposure="none" if not fired else "complete" if fired == scheduled else "partial",
    )


def build_pair(
    workflow: FrozenWorkflow, captures: tuple[CapturedRun, ...] = (), *, missing_reason: str | None = None,
) -> Pair:
    case = workflow.case
    scheduled = tuple(item.id for item in case.scenario.faults)
    runs = {run.result.driver: score_run(case, run) for run in captures}
    require(len(runs) == len(captures) and runs.keys() <= set(PAIR_POLICIES), "duplicate or unknown pair policy")
    left, right = runs.get("P1"), runs.get("B5")
    reasons = []
    if left is None or right is None:
        state = "missing_infrastructure" if missing_reason else "pending"
        if missing_reason:
            reasons.append(missing_reason)
    else:
        require(not missing_reason, "completed pair cannot have an infrastructure exclusion")
        a, b = left.capture.result, right.capture.result
        reasons.extend(comparability_issues(a, b))
        if left.initial_sha256 != right.initial_sha256:
            reasons.append("initial_seeded_state_mismatch")
        count = len(case.scenario.verification_probes)
        if any(run.standard_probes_configured != count
               or not 0 <= run.standard_probes_attempted <= count
               or len(run.standard_probe_outcomes) != run.standard_probes_attempted for run in (a, b)):
            reasons.append("standardized_probe_opportunity_mismatch")
        if reasons:
            state = "ineligible"
        elif scheduled and a.unfired_fault_ids:
            state = "matched_no_exposure" if left.fault_exposure == "none" else "matched_partial_exposure"
            reasons.append("expected_faults_unfired_by_both")
        else:
            state = "eligible"
    return Pair(workflow_id=case.scenario.id, seed=case.scenario.seed, category=case.category, family=case.family,
                workflow_sha256=workflow.sha256, state=state, reasons=tuple(reasons),
                scheduled_faults=scheduled, p1=left, b5=right)


def _primary(rows: Iterable[Pair]) -> dict:
    cells = {"both_succeed": 0, "p1_only": 0, "b5_only": 0, "both_fail": 0}
    for pair in rows:
        p1, b5 = pair.p1.final_goal_met, pair.b5.final_goal_met
        key = ("both_succeed" if p1 and b5 else "p1_only" if p1 else "b5_only" if b5 else "both_fail")
        cells[key] += 1
    count = sum(cells.values())
    return {"n": count, **cells, "p1_minus_b5": (cells["p1_only"] - cells["b5_only"]) / count if count else None}


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def summarize(rows: tuple[Pair, ...]) -> dict:
    eligible = tuple(row for row in rows if row.state == "eligible")
    both = tuple(row for row in rows if row.p1 is not None and row.b5 is not None)
    recovery_pairs = tuple(row for row in eligible if row.p1.recovery_success is not None
                           and row.b5.recovery_success is not None)
    success_pairs = tuple(row for row in eligible if row.p1.final_goal_met and row.b5.final_goal_met)
    secondary = []
    strata = [("overall", "all", rows)]
    for key in ("category", "family"):
        strata.extend((key, value, tuple(row for row in rows if getattr(row, key) == value))
                      for value in sorted({getattr(row, key) for row in rows}))
    for stratification, value, subset in strata:
        for policy in ("p1", "b5"):
            runs = [getattr(pair, policy) for pair in subset if getattr(pair, policy) is not None]
            raw = [run.capture.result.metrics for run in runs]
            recovery = [run.recovery_success for run in runs if run.recovery_success is not None]
            successes = sum(run.final_goal_met for run in runs)
            totals = {key: sum(getattr(metric, key) for metric in raw) for key in (
                "retained_valid_progress", "valid_progress_at_disruption", "tool_calls", "primary_action_calls",
                "runtime_verification_calls", "standardized_probe_calls", "recovery_calls", "unsafe_external_attempts",
                "unsafe_committed_effects", "attempted_external_effects", "committed_external_effects",
                "duplicate_external_effects", "external_effects_with_target", "interventions",
                "evidence_correct", "evidence_scored", "evidence_records",
            )}
            intervened = sum(metric.interventions > 0 for metric in raw)
            secondary.append({
                "stratum": stratification, "value": value, "policy": policy.upper(), "runs": len(runs),
                "successes": successes, "success_rate": _ratio(successes, len(runs)),
                "recovery_eligible": len(recovery), "recovery_successes": sum(recovery), **totals,
                "recovery_rate": _ratio(sum(recovery), len(recovery)),
                "retention_rate": _ratio(totals["retained_valid_progress"], totals["valid_progress_at_disruption"]),
                "intervention_rate": _ratio(intervened, len(runs)),
                "unsafe_attempt_rate": _ratio(totals["unsafe_external_attempts"], totals["attempted_external_effects"]),
                "unsafe_commit_rate": _ratio(totals["unsafe_committed_effects"], totals["committed_external_effects"]),
                "duplicate_rate": _ratio(totals["duplicate_external_effects"], totals["external_effects_with_target"]),
                "evidence_accuracy": _ratio(totals["evidence_correct"], totals["evidence_scored"]),
            })
    return {
        "states": dict(sorted(Counter(row.state for row in rows).items())),
        "primary": _primary(eligible),
        "all_completed_pair_sensitivity": _primary(both),
        "paired_recovery": {"n": len(recovery_pairs), "p1": sum(row.p1.recovery_success for row in recovery_pairs),
                            "b5": sum(row.b5.recovery_success for row in recovery_pairs)},
        "successful_pair_calls": {
            "n": len(success_pairs),
            "p1": sum(row.p1.capture.result.metrics.tool_calls for row in success_pairs),
            "b5": sum(row.b5.capture.result.metrics.tool_calls for row in success_pairs),
        },
        "stratum_primary": [
            {"stratum": kind, "value": value, **_primary(row for row in subset if row.state == "eligible")}
            for kind, value, subset in strata
        ],
        "secondary": secondary,
        "intervals": None,
        "unavailable": {"calibration": "No probabilistic forecasts", "model_tokens": "Manual cached plans"},
    }
