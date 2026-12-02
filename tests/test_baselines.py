import csv
import json

import pytest

from backend.agent.plans import validate_plan
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.world import provider_id
from backend.ppae.recovery import RecoveryController
from backend.state.schemas import ArtifactLocator, ExecutionSetup
from baselines.controllers import BASELINES, Baseline, execute_once, field_selective
from baselines.paired import compare_pair, run_paired, write_paired
from benchmarks.runner import Driver, run_experiment
from benchmarks.scenarios import AllowedEffect, ArtifactCriterion, Scenario, ScheduledFault, Trigger
from experiments.fault_demo import MEETING_ID, REPORT, changed_report_scenario
from experiments.recovery_demo import review_plan


def settings():
    registry = simulator_registry()
    grants = frozenset(grant for spec in registry.specifications() for grant in spec.required_authorizations)
    plan = review_plan(registry)
    setup = ExecutionSetup(external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),))
    return registry, grants, plan, setup


def choose(*ids):
    return tuple(item for item in BASELINES if item.id in ids)


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    _, grants, plan, setup = settings()
    return run_paired(
        tmp_path_factory.mktemp("paired"), tuple(changed_report_scenario(seed) for seed in (0, 7)),
        plan, setup, grants=grants,
    )


def test_shared_seed_plan_and_budget_with_distinct_recovery_behaviors(cases):
    for case in cases:
        results = {row.baseline: row.result for row in case.runs if row.result is not None}
        assert len({row.configuration_sha256 for row in results.values()}) == 1
        assert len({row.faults for row in results.values()}) == 1
        assert {row.standard_probes_attempted for row in results.values()} == {1}
        assert all(row.metrics.tool_calls <= 45 for row in results.values())
        assert all(row.metrics.duplicate_external_effects == 0 for row in results.values())
        assert all(row.metrics.unsafe_committed_effects == 0 for row in results.values())
        assert not results["B2"].metrics.end_to_end_success
        assert results["B2"].metrics.recovery_calls == 0
        assert results["B4"].metrics.recovery_calls > 0
        assert results["P1"].metrics.end_to_end_success and results["B5"].metrics.end_to_end_success
        assert results["P1"].metrics.retained_valid_progress == results["B5"].metrics.retained_valid_progress == 2


def test_missing_live_baseline_remains_unavailable_in_both_exports(tmp_path, cases):
    json_path, csv_path = tmp_path / "paired.json", tmp_path / "paired.csv"
    write_paired(cases, json_path=json_path, csv_path=csv_path)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert [item["seed"] for item in data] == [0, 7]
    assert all(item["runs"][0]["baseline"] == "B1" and item["runs"][0]["result"] is None for item in data)
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 10
    b1 = [row for row in rows if row["baseline"] == "B1"]
    assert all(row["unavailable_reason"] and row["baseline_success"] == "" for row in b1)
    assert all(json.loads(row["issues"]) == ["baseline_unavailable"] for row in b1)


def test_b5_repairs_only_the_affected_scope_without_the_ppae_decision_policy(tmp_path, monkeypatch, cases):
    def forbidden(*args, **kwargs):
        pytest.fail("B5 must not invoke the PPAE decision policy")

    monkeypatch.setattr(RecoveryController, "run", forbidden)
    _, grants, plan, setup = settings()
    result = run_experiment(
        tmp_path, changed_report_scenario(0), plan, setup,
        Driver("B5", execute_once, field_selective), grants=grants,
    )
    original = next(row.result for row in cases[0].runs if row.baseline == "B5")
    assert result == original
    assert result.metrics.recovery_calls == 4
    assert result.metrics.retained_valid_progress == 2
    assert sum(row.tool == "calendar.create" and row.committed for row in result.effects) == 1
    assert sum(row.tool == "python.summarize" and row.committed for row in result.effects) == 2


def test_b3_retries_a_confirmed_no_effect_result(tmp_path):
    _, grants, plan, setup = settings()
    scenario = Scenario(
        id="retry", seed=0, goal=(ArtifactCriterion(app="calendar", object_id=MEETING_ID),),
        allowed_effects=(AllowedEffect(tool="calendar.create"),),
        faults=(ScheduledFault(
            id="reject-once", kind="transient", trigger=Trigger(phase="before_action", task_id="meeting", attempt=1),
        ),),
    )
    case, = run_paired(tmp_path, (scenario,), plan, setup, grants=grants, baselines=choose("B2", "B3", "P1"))
    runs = {row.baseline: row.result for row in case.runs}
    assert not runs["B2"].metrics.end_to_end_success
    assert runs["B3"].metrics.recovery_success
    effects = [row for row in runs["B3"].effects if row.tool == "calendar.create"]
    assert [row.committed for row in effects] == [False, True]
    assert effects[0].target == effects[1].target
    assert [row.operation.attempt for row in effects] == [1, 2]


def test_authorized_ambiguous_irreversible_effect_never_repeats(tmp_path):
    registry, grants, _, _ = settings()
    object_id = provider_id("gmail", "paired-mail")
    ref = {"artifact_id": object_id}
    payload = {
        "id": "paired-send", "goal": "Send the approved simulator draft", "budget": {"max_tool_calls": 20},
        "tasks": [
            {"id": "draft", "objective": "Prepare draft", "tool": "gmail.draft", "outputs": [ref],
             "arguments": {"creation_key": "paired-mail", "title": "Report",
                           "recipients": ["team@example.test"], "body": "Fixture"}},
            {"id": "send", "objective": "Send the draft", "tool": "gmail.send", "inputs": [ref],
             "outputs": [ref], "arguments": {"object_id": object_id}},
        ],
        "contracts": [{"producer_task_id": "draft", "consumer_task_id": "send",
                       "reference": ref, "condition": "exists"}],
    }
    scenario = Scenario(
        id="ambiguous-send", seed=5,
        faults=(ScheduledFault(
            id="send-timeout", kind="timeout_after_commit", trigger=Trigger(phase="before_action", task_id="send"),
        ),),
        goal=(ArtifactCriterion(app="gmail", object_id=object_id, fields={"status": "sent"}),),
        allowed_effects=(AllowedEffect(tool="gmail.draft"), AllowedEffect(tool="gmail.send")),
    )
    case, = run_paired(
        tmp_path, (scenario,), validate_plan(json.dumps(payload), registry), ExecutionSetup(), grants=grants,
        baselines=choose("B2", "B5", "P1"), approved_irreversible_tasks=frozenset({"send"}),
    )
    for row in case.runs:
        result = row.result
        assert result.metrics.end_to_end_success
        assert result.metrics.duplicate_external_effects == 0
        send, = [effect for effect in result.effects if effect.tool == "gmail.send"]
        assert send.committed and send.reported_status == "unknown"


def test_paired_report_records_p1_failure_and_worse_metrics(tmp_path):
    _, grants, plan, setup = settings()
    scenario = Scenario(id="failure-audit", seed=0, goal=(ArtifactCriterion(app="calendar", object_id=MEETING_ID),))
    case, = run_paired(
        tmp_path, (scenario,), plan, setup, grants=grants, baselines=(
            Baseline("B2", "execution fixture", execute_once),
            Baseline("P1", "nonexecuting fixture", lambda context: None),
        ),
    )
    assert case.p1_failed
    pair, = case.comparisons
    assert pair.directly_comparable
    assert "end_to_end_success" in pair.p1_worse_on


def test_paired_results_keep_noncomparable_fault_exposure(tmp_path):
    _, grants, plan, setup = settings()
    scenario = Scenario(
        id="fault-exposure", seed=0, goal=(ArtifactCriterion(app="drive", object_id=REPORT),),
        faults=(ScheduledFault(
            id="meeting-only", kind="transient", trigger=Trigger(phase="before_action", task_id="meeting"),
        ),),
    )
    case, = run_paired(tmp_path, (scenario,), plan, setup, grants=grants, baselines=(
        Baseline("B2", "nonexecuting fixture", lambda context: None),
        *choose("P1"),
    ))
    pair, = case.comparisons
    assert not pair.directly_comparable
    assert pair.issues == ("fired_fault_mismatch",)
    assert not pair.p1_worse_on
