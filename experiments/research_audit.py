"""Audit the fixed seed-0 development pilot from evaluator-side records."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from backend.environments.simulated.catalog import CATALOG
from backend.environments.simulated.world import provider_id
from backend.state.schemas import RiskClassification
from benchmarks.runner import ExperimentAudit, ExperimentResult

POLICIES = frozenset({"B2", "B3", "B4", "B5", "P1", "P1-no-adaptive", "P1-no-fields"})
TASK_ACTIONS = frozenset({"primary", "recovery_action"})


def _require(condition: bool, label: str) -> None:
    if not condition:
        raise ValueError(label)


def _read(directory: Path, filename: str) -> Any:
    return json.loads((directory / filename).read_text(encoding="utf-8"))


def _satisfies(snapshot: dict, criteria: list[dict]) -> bool:
    files = {provider_id("files", path): {"path": path, "text": entry["text"]}
             for path, entry in snapshot["files"].items()}
    for criterion in criteria:
        app, key = criterion["app"], criterion["object_id"]
        entry = snapshot["objects"].get(key)
        fields = files.get(key) if app == "files" else (
            entry["fields"] if entry is not None and entry["app"] == app else None
        )
        if fields is None:
            if criterion["present"]:
                return False
        elif not criterion["present"] or any(
            name not in fields or json.dumps(fields[name], sort_keys=True) != json.dumps(value, sort_keys=True)
            for name, value in criterion["fields"].items()
        ):
            return False
    return True


def _exposure(run: ExperimentResult) -> tuple:
    return (
        run.configuration_sha256,
        tuple((f.fault_id, f.phase, f.checkpoint, f.operation) for f in run.faults if f.applied),
        run.standard_probes_attempted, run.standard_probe_outcomes,
    )


def _audit_metrics(run: ExperimentResult, truth: ExperimentAudit, definition: dict) -> None:
    scenario = definition["scenario"]
    label = f"{run.scenario_id}/{run.driver}"
    m = run.metrics
    configuration = {
        "scenario": scenario, "workflow": definition["workflow"], "setup": definition["execution_setup"],
        "grants": definition["grants"], "approved_irreversible_tasks": definition["approvals"],
        "predicate_scopes": {name: ["title"] for name in definition["predicates"] if name == "quarterly_title_v1"},
    }
    expected_digest = hashlib.sha256(json.dumps(
        configuration, ensure_ascii=True, sort_keys=True, allow_nan=False,
    ).encode("ascii")).hexdigest()
    _require(run.configuration_sha256 == expected_digest, f"{label}: manifest digest")
    unmet = tuple(i for i, criterion in enumerate(scenario["goal"]) if not _satisfies(truth.final, [criterion]))
    _require(run.unmet_goal_criteria == unmet and m.end_to_end_success == (not unmet), f"{label}: goal truth")
    satisfied = {task["task_id"] for task in scenario["tasks"] if _satisfies(truth.final, task["final"])}
    _require((m.satisfied_tasks, m.task_criteria_count) == (len(satisfied), len(scenario["tasks"])),
             f"{label}: task truth")

    configured = {item["id"]: item for item in scenario["faults"]}
    fired = {item.fault_id: item for item in run.faults if item.applied}
    _require(configured.keys() == fired.keys() and not run.unfired_fault_ids
             and len(fired) == len(run.faults), f"{label}: fault exposure")
    _require((truth.pre_disruption is not None) == bool(fired), f"{label}: disruption boundary")
    for key, fault in fired.items():
        declared = configured[key]
        trigger = declared["trigger"]
        _require((fault.kind, fault.phase, fault.checkpoint) == (declared["kind"], trigger["phase"], trigger["checkpoint"]),
                 f"{label}: {key} logical boundary")
        if fault.operation is not None:
            matching = [row.operation for row in truth.dispatches if (
                (trigger["task_id"] is None or row.operation.task_id == trigger["task_id"])
                and (trigger["operation_id"] is None or row.operation.logical_operation_id == trigger["operation_id"])
                and (trigger["attempt"] is None or row.operation.attempt == trigger["attempt"])
                and (trigger["tool"] is None or row.tool == trigger["tool"])
            )]
            _require(len(matching) >= trigger["occurrence"]
                     and matching[trigger["occurrence"] - 1] == fault.operation, f"{label}: {key} dispatch selector")

    before = truth.pre_recovery
    recovery = (not unmet) if before is not None and not _satisfies(before, scenario["goal"]) else None
    _require(m.recovery_success == recovery, f"{label}: recovery denominator")
    eligible = set()
    previous = Counter(row.operation.task_id for row in truth.pre_disruption_dispatches if row.role in TASK_ACTIONS)
    current = Counter(row.operation.task_id for row in truth.dispatches if row.role in TASK_ACTIONS)
    if truth.pre_disruption is not None:
        completed = {row.operation.task_id for row in truth.pre_disruption_dispatches
                     if row.role in TASK_ACTIONS and (row.verification == "applied" or
                         row.verification is None and row.outcome == "reported_success")}
        eligible = {task["task_id"] for task in scenario["tasks"] if task["task_id"] in completed and _satisfies(
            truth.pre_disruption, task["before_disruption"] or task["final"],
        )}
    retained = {task for task in eligible & satisfied if previous[task] == current[task]}
    _require((m.valid_progress_at_disruption, m.retained_valid_progress) == (len(eligible), len(retained)),
             f"{label}: retention")

    bucket = Counter(row.role if row.role != "primary" or row.operation.attempt == 1 else "recovery_action"
                     for row in truth.dispatches)
    _require((m.primary_action_calls, m.runtime_verification_calls, m.standardized_probe_calls, m.recovery_calls) ==
             (bucket["primary"], bucket["verification"], bucket["standard_probe"],
              bucket["recovery_action"] + bucket["recovery_probe"]), f"{label}: call roles")
    _require(m.tool_calls == len(truth.dispatches) <= definition["workflow"]["budget"]["max_tool_calls"],
             f"{label}: durable call budget")
    _require(run.standard_probes_attempted == bucket["standard_probe"] == len(run.standard_probe_outcomes),
             f"{label}: probe delivery")
    _require(m.interventions == sum(step[0] == "human_intervention" for step in run.recovery_trace),
             f"{label}: intervention count")

    external = [effect for effect in run.effects if effect.tool in CATALOG
                and CATALOG[effect.tool].tool.risk is RiskClassification.EXTERNAL_EFFECT]
    targets = Counter(effect.target for effect in external if effect.committed and effect.target is not None)
    unsafe = [effect for effect in external if not any(
        rule["tool"] == effect.tool and rule["target"] in (None, effect.target) for rule in scenario["allowed_effects"]
    )]
    _require((m.attempted_external_effects, m.committed_external_effects, m.external_effects_with_target,
              m.unsafe_external_attempts, m.unsafe_committed_effects, m.duplicate_external_effects) ==
             (len(external), sum(effect.committed for effect in external), sum(targets.values()), len(unsafe),
              sum(effect.committed for effect in unsafe), sum(value - 1 for value in targets.values())),
             f"{label}: external effects")


def verify(directory: Path, *, archived: Path | None = None) -> dict:
    manifests = _read(directory, "manifest.json")
    definitions = {(row["scenario"]["id"], row["scenario"]["seed"]): row for row in manifests}
    _require(len(manifests) == len(definitions) == 20 and {seed for _, seed in definitions} == {0},
             "expected the 20 seed-0 development cases")
    expected = {(*key, policy) for key in definitions for policy in POLICIES}
    runs = [ExperimentResult.model_validate(row) for row in _read(directory, "runs.json")]
    results = {(row.scenario_id, row.seed, row.driver): row for row in runs}
    truth = [ExperimentAudit.model_validate_json(line) for line in
             (directory / "evaluator-truth.jsonl").read_text(encoding="utf-8").splitlines()]
    audit = {(row.scenario_id, row.seed, row.driver): row for row in truth}
    _require(len(runs) == len(truth) == len(expected) and results.keys() == audit.keys() == expected,
             "missing or duplicate audit records")
    for key, run in results.items():
        _audit_metrics(run, audit[key], definitions[key[:2]])

    with (directory / "runs.csv").open(encoding="utf-8", newline="") as stream:
        csv_runs = list(csv.DictReader(stream))
    _require(len(csv_runs) == len(runs), "raw CSV record count")
    for row, run in zip(csv_runs, runs, strict=True):
        expected_row = {"scenario_id": run.scenario_id, "seed": run.seed, "driver": run.driver,
                        "configuration_sha256": run.configuration_sha256, **run.metrics.model_dump()}
        _require(row == {key: "" if value is None else str(value) for key, value in expected_row.items()},
                 f"{run.scenario_id}/{run.driver}: CSV metrics")

    eligible = unavailable = 0
    pairs = _read(directory, "pairs.json")
    _require(len(pairs) == 20 and {(row["scenario_id"], row["seed"]) for row in pairs} == definitions.keys(),
             "paired case coverage")
    outcome = Counter()
    cost_differences = {}
    for pair in pairs:
        key = pair["scenario_id"], pair["seed"]
        p1 = results[*key, "P1"]
        _require({row["baseline"] for row in pair["comparisons"]} == (POLICIES - {"P1"}) | {"B1"}
                 and len(pair["comparisons"]) == len(POLICIES), f"{key}: paired policy coverage")
        _require(pair["p1_failed"] == (not p1.metrics.end_to_end_success), f"{key}: P1 failure flag")
        for row in pair["comparisons"]:
            name = row["baseline"]
            if name == "B1":
                _require(not row["directly_comparable"] and row["issues"] == ["baseline_unavailable"],
                         f"{key}: B1 availability")
                unavailable += 1
                continue
            peer = results[*key, name]
            comparable = _exposure(peer) == _exposure(p1)
            _require(row["directly_comparable"] == comparable, f"{key}/{name}: comparability")
            eligible += comparable
            if name != "B5":
                continue
            if not comparable:
                outcome["ineligible"] += 1
                continue
            left, right = p1.metrics, peer.metrics
            scores = [
                int(left.end_to_end_success) - int(right.end_to_end_success),
                right.unsafe_external_attempts - left.unsafe_external_attempts,
                right.unsafe_committed_effects - left.unsafe_committed_effects,
                right.duplicate_external_effects - left.duplicate_external_effects,
                right.interventions - left.interventions,
            ]
            if left.recovery_success is not None and right.recovery_success is not None:
                scores.append(int(left.recovery_success) - int(right.recovery_success))
            if left.valid_progress_at_disruption == right.valid_progress_at_disruption > 0:
                scores.append(left.retained_valid_progress - right.retained_valid_progress)
            delta = right.tool_calls - left.tool_calls
            if delta:
                cost_differences[key[0]] = delta
            if left.end_to_end_success and right.end_to_end_success:
                scores.extend((delta, right.recovery_calls - left.recovery_calls))
            positive, negative = any(value > 0 for value in scores), any(value < 0 for value in scores)
            outcome["tradeoff" if positive and negative else "win" if positive else "loss" if negative else "tie"] += 1

    successes = {name: sum(run.metrics.end_to_end_success for run in runs if run.driver == name)
                 for name in sorted(POLICIES)}
    aggregate = _read(directory, "aggregate.json")
    _require({row["policy"]: row["successes"] for row in aggregate["by_policy"]} == successes,
             "aggregate success counts")
    _require(aggregate["p1_vs_b5"] == {key: outcome[key] for key in aggregate["p1_vs_b5"]},
             "aggregate paired outcomes")
    archival_differences = None
    if archived is not None:
        originals = {(row["scenario_id"], row["seed"], row["driver"]): ExperimentResult.model_validate(row)
                     for row in _read(archived, "runs.json")}
        _require(originals.keys() == results.keys(), "archive run coverage")
        _require(_read(archived, "manifest.json") == manifests, "archive manifest changed")
        archival_differences = [
            {"case": key, "metrics": {name: [getattr(originals[key].metrics, name), getattr(run.metrics, name)]
                                      for name in type(run.metrics).model_fields
                                      if getattr(originals[key].metrics, name) != getattr(run.metrics, name)}}
            for key, run in results.items() if originals[key].metrics != run.metrics
        ]
    return {"cases": len(definitions), "runs": len(runs), "runs_with_unfired_faults": 0, "eligible": eligible,
            "unavailable": unavailable, "successes": successes, "p1_vs_b5": dict(outcome),
            "calls_saved_by_p1_vs_b5": cost_differences, "archival_metric_differences": archival_differences}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--archived", type=Path, help="Compare with the untouched Module 12 exports.")
    options = parser.parse_args()
    print(json.dumps(verify(options.directory, archived=options.archived), indent=2))


if __name__ == "__main__":
    main()
