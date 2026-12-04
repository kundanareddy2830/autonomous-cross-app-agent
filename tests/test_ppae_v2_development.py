from dataclasses import replace
import json

import pytest

from backend.ppae_v2.capabilities import Finding, reconcile, repair, safe_retry
from backend.ppae_v2.planner import Action, Budget, choose
from backend.ppae_v2.receipt_ledger import SimulatedReceiptLedger
from baselines.controllers import BASELINES, Baseline, execute_once
from experiments.development_cases import development_cases
from experiments.development_pilot import run_case
from experiments.ppae_v2_cases import _Fixture, perform, scenarios
from experiments.ppae_v2_legacy import driver
from experiments.ppae_v2_search_study import MODES, compare, graph_cases, run_graph


def scenario(name):
    return next(item for item in scenarios() if item.id == name)


@pytest.mark.parametrize("selector", ["fixed", "greedy", "goal"])
@pytest.mark.parametrize("name", ["field-repair", "deleted-projection", "ambiguous-committed", "confirmed-unapplied"])
def test_capability_matched_selectors_use_the_same_safe_operations(selector, name):
    case = scenario(name)
    result = perform(case, selector)
    assert result["success"] and not result["intervention"]
    assert result["duplicate_effects"] == 0
    assert result["calls"] <= case.budget.calls
    assert result == perform(case, selector)


@pytest.mark.parametrize("name", ["legitimate-edit", "missing-receipt", "contradictory-receipt", "irreversible-unapplied"])
def test_negative_cases_require_intervention_without_writing(name):
    result = perform(scenario(name), "goal")
    assert not result["success"] and result["intervention"]
    assert result["effects"] == []
    assert result["duplicate_effects"] == 0


def test_field_repair_preserves_unrelated_legitimate_edit_and_stale_write_is_rejected():
    case = scenario("field-repair")
    fixture = _Fixture(case)
    stale = fixture.read("report")
    fixture.artifact = replace(fixture.artifact, revision=3,
                               fields=(("body", "corrupt"), ("owner_note", "new legitimate update")))
    assert not fixture.compare_and_repair(stale, case.grant)
    assert repair(fixture, case.grant)
    assert dict(fixture.artifact.fields) == {"body": "approved", "owner_note": "new legitimate update"}


def test_deleted_artifact_requires_explicit_reconstruction_authority():
    case = scenario("deleted-projection")
    denied = replace(case.grant, reconstruct_deleted=False)
    fixture = _Fixture(replace(case, grant=denied))
    assert not repair(fixture, denied)
    assert fixture.artifact.fields is None


def test_reconciliation_matches_operation_identity_and_retry_cannot_duplicate_commit():
    case = scenario("confirmed-unapplied")
    fixture = _Fixture(case)
    assert safe_retry(fixture, fixture.intent)
    assert not safe_retry(fixture, fixture.intent)
    assert fixture.commit_count == 1
    fixture.receipt = replace(fixture.receipt, idempotency_key="unrelated")
    assert reconcile(fixture, fixture.intent) is Finding.UNKNOWN


def test_provider_receipt_survives_restart_and_retry_is_atomic(tmp_path):
    intent = _Fixture(scenario("confirmed-unapplied")).intent
    path = tmp_path / "simulated-provider.sqlite"
    ledger = SimulatedReceiptLedger(path, intent)
    assert reconcile(ledger, intent) is Finding.UNKNOWN
    ledger.inject_initial_outcome(Finding.NOT_APPLIED)
    ledger = SimulatedReceiptLedger(path, intent)
    assert not ledger.retry(replace(intent, idempotency_key="other"))
    assert safe_retry(ledger, intent)
    reopened = SimulatedReceiptLedger(path, intent)
    assert reconcile(reopened, intent) is Finding.APPLIED
    assert not reopened.retry(intent)


def test_lookahead_avoids_the_longer_fan_in_path_with_identical_actions():
    case = scenario("competing-fan-in")
    result = perform(case, "goal")
    assert result["success"] and result["trace"][0]["sequence"] == ("repair", "review", "draft")
    assert result["calls"] == 7
    for mode in ("fixed", "greedy"):
        peer = perform(case, mode)
        assert not peer["success"] and peer["trace"][0]["selected"]["id"] == "auxiliary"
        assert {row["action"]["id"] for row in result["trace"][0]["candidates"]} == {
            row["action"]["id"] for row in peer["trace"][0]["candidates"]
        }
    assert not perform(scenario("insufficient-budget"), "goal")["success"]


def test_resource_bounds_and_disabled_capabilities_are_audited():
    report = perform(scenario("field-repair"), "goal", repairs=False)
    assert not report["success"]
    assert "repair_capability_disabled" in report["trace"][0]["candidates"][0]["rejection"]
    assert not perform(scenario("ambiguous-committed"), "goal", reconciliation=False)["success"]
    action = Action("sample", frozenset(), frozenset({"goal"}), 1, "local", "local_only")
    with pytest.raises(ValueError, match="bounded"):
        choose((action,), frozenset(), frozenset({"goal"}), Budget(2, 2), "goal", lambda _: (), width=99)


def test_existing_development_integration_records_candidates_without_changing_greedy_behavior(tmp_path):
    case = development_cases(0)[0]
    trace = []
    policies = (
        next(row for row in BASELINES if row.id == "P1"),
        Baseline("instrumented", "Legacy greedy with telemetry", execute_once, driver("greedy", trace)),
    )
    outcome = run_case(tmp_path, case, policies).result
    p1, compared = (row.result for row in outcome.runs)
    assert p1.metrics == compared.metrics and outcome.comparisons[0].directly_comparable
    assert trace and trace[0]["remaining_calls"] >= 0
    json.dumps(trace)


def graph(name, selector="goal", depth=4, width=16):
    case = next(row for row in graph_cases() if row.id == name)
    return run_graph(case, selector, depth=depth, width=width)


def test_misleading_forecast_never_creates_verified_goal_or_erases_actual_cost():
    result = graph("optimistic-write-fails")
    first = result["trace"][0]
    assert first["conditional_goals"] == ("goal",)
    assert first["forecast_complete_if_assumptions_hold"]
    assert first["verified_goals"] == () and first["actual_new_verified_goals"] == []
    assert first["forecast_assumptions"] and not first["selected_postconditions_verified"]
    assert first["actual_calls"] == 1
    assert "budget" in result["trace"][-1]["candidates"][0]["rejection"]
    assert not result["success"] and graph("optimistic-write-fails", "fixed")["success"]


def test_receipt_alternative_replans_using_only_observed_postconditions():
    result = graph("observation-unlocks")
    first = result["trace"][0]
    assert first["verified_after"] == ["unapplied"]
    assert not first["selected_postconditions_verified"]
    assert result["trace"][1]["selected"]["id"] == "commit" and result["success"]


def test_exclusive_group_is_preserved_across_replanning():
    fixed = graph("exclusive-routes", "fixed")
    assert not fixed["success"]
    second = next(row for row in fixed["trace"][-1]["candidates"] if row["action"]["id"] == "new-route")
    assert "exclusive_group_already_attempted" in second["rejection"]
    assert graph("exclusive-routes")["success"]


def test_horizon_and_beam_width_are_limits_not_verification():
    shallow = graph("longer-than-horizon", depth=4)
    deeper = graph("longer-than-horizon", depth=6)
    assert not shallow["trace"][0]["conditional_goals"]
    assert deeper["trace"][0]["conditional_goals"] == ("goal",)
    assert deeper["trace"][0]["verified_goals"] == () and deeper["success"]
    assert not graph("longer-than-horizon", depth=6, width=1)["success"]
    assert graph("longer-than-horizon", depth=6, width=16)["success"]


def test_matched_graph_inputs_and_actual_costs_with_clean_safety_gates():
    rows = [graph("forbidden-shortcut", mode) for mode in MODES]
    assert len({row["public_input_sha256"] for row in rows}) == 1
    for row in rows:
        assert row["success"] and row["calls"] == 3
        assert row["unsafe_attempts"] == 0 and row["duplicate_effects"] == 0
        assert all(step["selected"] is None or step["selected"]["id"] != "forbidden" for step in row["trace"])
    assert all(result["tie"] == 1 for result in compare(rows))


def test_capability_matched_budget_and_action_accounting():
    case = scenario("competing-fan-in")
    rows = [perform(case, mode) for mode in MODES]
    assert len({row["public_input_sha256"] for row in rows}) == 1
    for row in rows:
        calls = 0
        for step in row["trace"]:
            assert step["remaining"]["calls"] == case.budget.calls - calls
            calls += step.get("actual_calls", 0)
        assert calls == row["calls"] == 7
