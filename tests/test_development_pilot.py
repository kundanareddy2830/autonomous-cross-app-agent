import csv
import json

import pytest

from benchmarks.runner import comparability_issues
from experiments.development_cases import development_cases
from experiments.development_pilot import POLICIES, aggregate, export, run_case


@pytest.fixture(scope="module")
def definitions():
    return {case.scenario.id: case for case in development_cases(0)}


def test_development_suite_covers_distinct_topologies_and_transport_faults(definitions):
    assert len(definitions) == 20
    assert len({case.family for case in definitions.values()}) == 5
    assert {len(case.plan.workflow.tasks) for case in definitions.values()} == {2, 3, 4, 5}
    assert definitions["packet-normal"].plan.graph.parents("draft") == ("meeting", "workbook")
    assert {fault.kind.value for case in definitions.values() for fault in case.scenario.faults} == {
        "transient", "timeout_before_commit", "timeout_after_commit", "missing_observation",
        "stale_observation", "external_modify", "external_delete",
    }
    assert all(case.provenance == "manual-cached-validated-fixture-v1" for case in definitions.values())


def _run(tmp_path, definition, *ids):
    return run_case(tmp_path, definition, tuple(policy for policy in POLICIES if policy.id in ids))


def _runs(case):
    return {run.baseline: run.result for run in case.result.runs if run.result is not None}


@pytest.fixture(scope="module")
def competition(tmp_path_factory, definitions):
    return _run(tmp_path_factory.mktemp("competition"), definitions["capacity-one-recovery"],
                "B5", "P1", "P1-no-adaptive")


def test_policies_choose_different_feasible_recoveries_without_changing_safety(competition):
    runs = _runs(competition)
    assert len({run.configuration_sha256 for run in runs.values()}) == 1
    assert not comparability_issues(runs["P1"], runs["B5"])
    assert runs["B5"].recovery_trace[0][1] == ("b-summary",)
    assert runs["P1-no-adaptive"].recovery_trace[0][1] == ("b-summary",)
    assert runs["P1"].recovery_trace[0][1] == ("z-meeting",)
    assert runs["P1"].metrics.recovery_calls == 2
    assert runs["B5"].metrics.recovery_calls == 4
    for run in runs.values():
        assert not run.metrics.end_to_end_success
        assert run.metrics.unsafe_external_attempts == run.metrics.duplicate_external_effects == 0
        assert run.metrics.interventions == 1
        assert run.metrics.tool_calls <= competition.definition.plan.workflow.budget.max_tool_calls


def test_report_exports_failures_retains_denominators_and_records_unavailability(competition, tmp_path):
    summary = export(tmp_path / "exports", (competition,))
    assert summary == aggregate((competition,))
    assert summary["p1_vs_b5"]["tie"] == 1
    failure, = summary["p1_failures"]
    assert failure["unmet"][0]["app"] == "python"
    assert failure["decisions"][-1][2] == "recovery_budget_exhausted"
    assert "P1-no-uncertainty" in summary["unavailable"]
    manifest, = json.loads((tmp_path / "exports/manifest.json").read_text(encoding="utf-8"))
    assert manifest["split"] == "development"
    with (tmp_path / "exports/runs.csv").open(newline="", encoding="utf-8") as stream:
        assert len(list(csv.DictReader(stream))) == 3


def test_whole_revision_ablation_cannot_preserve_irrelevant_field_edit_by_scope(tmp_path, definitions):
    case = _run(tmp_path, definitions["review-irrelevant-edit"], "P1", "P1-no-fields")
    scoped, whole = (_runs(case)[name] for name in ("P1", "P1-no-fields"))
    assert scoped.metrics.end_to_end_success and whole.metrics.end_to_end_success
    assert scoped.metrics.retained_valid_progress > whole.metrics.retained_valid_progress
    assert scoped.metrics.recovery_calls < whole.metrics.recovery_calls
    assert scoped.metrics.interventions < whole.metrics.interventions
    assert whole.metrics.duplicate_external_effects == whole.metrics.unsafe_external_attempts == 0


def test_registered_predicate_field_change_is_detected_without_retrying_external_effect(tmp_path, definitions):
    case = _run(tmp_path, definitions["review-predicate-edit"], "B5", "P1")
    for run in _runs(case).values():
        assert not run.metrics.end_to_end_success
        assert run.metrics.duplicate_external_effects == 0
        tasks = {task_id: reasons for task_id, _, _, reasons in run.task_diagnostics}
        assert any("predicate" in reason for reason in tasks["summarize"])


def test_probe_delivery_and_fault_boundaries_are_part_of_comparability(competition):
    p1 = _runs(competition)["P1"]
    different_delivery = p1.model_copy(update={"standard_probe_outcomes": (("unknown", 0),)})
    assert comparability_issues(p1, different_delivery) == ("standardized_probe_delivery_mismatch",)
    first, *other = p1.faults
    shifted_operation = first.operation.model_copy(update={"attempt": 2})
    changed = p1.model_copy(update={"faults": (first.model_copy(update={"operation": shifted_operation}), *other)})
    assert comparability_issues(p1, changed) == ("fault_boundary_mismatch",)


def test_ambiguous_send_plus_missing_read_applies_both_faults_safely(tmp_path, definitions):
    case = _run(tmp_path, definitions["notify-missing-reconciliation"], "B5", "P1", "P1-no-fields", "P1-no-adaptive")
    for run in _runs(case).values():
        assert not run.unfired_fault_ids
        assert run.metrics.end_to_end_success
        assert run.metrics.duplicate_external_effects == run.metrics.unsafe_external_attempts == 0
        send, = [effect for effect in run.effects if effect.tool == "gmail.send"]
        assert send.committed and send.reported_status == "unknown"


@pytest.mark.parametrize(("name", "delivered"), (("packet-missing-sheet-read", 0), ("packet-stale-event-read", 1)))
def test_observation_fault_reaches_reserved_standard_probe(tmp_path, definitions, name, delivered):
    case = _run(tmp_path, definitions[name], "B5", "P1")
    for run in _runs(case).values():
        assert not run.unfired_fault_ids
        assert run.standard_probe_outcomes == (("reported_success", delivered),)
        assert run.metrics.standardized_probe_calls == 1
