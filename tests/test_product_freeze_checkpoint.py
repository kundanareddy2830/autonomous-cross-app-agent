import json

import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.product.plans import catalog_proposer
from backend.product.google import GoogleWorkspace, WorkspaceResources
from backend.product.local import LocalWorkspace
from backend.product.recovery import RecoveryPolicy
from backend.product.runtime import Runtime
from experiments.product_independent_evaluation import (
    authorized_fixtures, evaluate, fingerprint, score,
)
from experiments.product_fixture_diagnostics import synthetic_fixtures


class MockTransport:
    account_id = "mock-account"

    def __init__(self):
        self.calls = []
        self.responses = {}

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.responses.get(path, {})


def test_google_mock_request_boundaries():
    transport = MockTransport()
    resources = WorkspaceResources("mock-account", "report", "book", "Summary!A1:B1", "cal")
    provider = GoogleWorkspace(transport, resources)
    transport.responses["/drive/v3/files/report?alt=media"] = {"period": "Q4", "revenue": 42}
    assert provider.read("drive:quarterly").fields == {"period": "Q4", "revenue": 42}
    with pytest.raises(PermissionError, match="enablement"):
        provider.create("sheets:fixture", "operation", {"period": "Q4", "revenue": 42})
    assert len(transport.calls) == 1

    enabled = GoogleWorkspace(transport, resources, writes_enabled=True)
    enabled.create("sheets:fixture", "operation", {"period": "Q4", "revenue": 42})
    assert transport.calls[-1][0] == "PUT"
    assert transport.calls[-1][2] == {"values": [["Q4", 42]]}
    sheet_path = "/v4/spreadsheets/book/values/Summary%21A1%3AB1?valueRenderOption=UNFORMATTED_VALUE"
    transport.responses[sheet_path] = {"values": [["Q4", 42]]}
    assert enabled.read("sheets:fixture").fields == {"period": "Q4", "revenue": 42}
    key = "a" * 32
    fields = {"summary": "Review", "start": "2026-12-23T08:00:00Z",
              "end": "2026-12-23T08:30:00Z", "timezone": "UTC"}
    enabled.create(f"calendar:{key}", "operation", fields)
    assert transport.calls[-1][1].endswith("?sendUpdates=none")
    assert "attendees" not in transport.calls[-1][2]
    transport.responses[f"/calendar/v3/calendars/cal/events/{key}"] = dict(
        transport.calls[-1][2], status="confirmed", extendedProperties={"private": {"operation": "operation"}},
    )
    observation = enabled.read(f"calendar:{key}")
    assert observation is not None and observation.fields == fields and observation.operation is None
    assert not RecoveryPolicy().confirms(observation, target=f"calendar:{key}", operation="operation",
                                         expected=fields, acknowledged=False, account_id=resources.account_id)
    transport.account_id = "other"
    with pytest.raises(PermissionError, match="changed"):
        enabled.read("drive:quarterly")


def test_model_route_cannot_add_apps_or_change_policy(tmp_path):
    world = LocalWorkspace(tmp_path / "provider.sqlite")
    runtime = Runtime(tmp_path / "ledger.sqlite", world,
                      propose=catalog_proposer(MockPlannerModel(('{"applications":["sheets"]}',))))
    run = runtime.preview("Prepare a spreadsheet")
    assert run["planner"] == "model-catalog"
    assert [step["app"] for step in run["steps"]] == ["sheets"]
    invalid = Runtime(tmp_path / "ledger.sqlite", world,
                      propose=lambda goal, catalog: '{"applications":["sheets","calendar"]}')
    with pytest.raises(ValueError, match="scope"):
        invalid.preview("Prepare a spreadsheet")


def test_synthetic_launcher_scores_exact_exclusions(tmp_path):
    output = tmp_path / "synthetic"
    report = evaluate(synthetic_fixtures(), output)
    assert report["eligible"] == 3 and report["cells"]["scoped_only"] == 1
    assert report["equivalence_discrepancies"] == 0
    assert report["dispositions"]["onboarding-packet"] == "matched-no-exposure"
    rows = {arm: json.loads((output / "stock-audit" / f"{arm}.json").read_text()) for arm in report["safety"]}
    missing = score([{"id": "edit", "family": "synthetic", "runs": dict(rows, whole=None)}])
    assert missing["dispositions"]["edit"] == "missing-infrastructure-run"
    rows["whole"]["fault_targets"] = []
    asymmetric = score([{"id": "edit", "family": "synthetic", "runs": rows}])
    assert asymmetric["exposure_mismatches"]["edit"] == ["asymmetric-fault-targets"]
    rows["whole"]["configuration"] = "different"
    with pytest.raises(ValueError, match="configuration"):
        score([{"id": "edit", "family": "synthetic", "runs": rows}])
    with pytest.raises(FileExistsError):
        evaluate([], output)


def test_bad_authorization_never_touches_roster(tmp_path):
    record = tmp_path / "approval.json"
    record.write_text("{}", encoding="utf-8")
    unseen = tmp_path / "must-not-be-opened.json"
    with pytest.raises(PermissionError, match="fingerprint"):
        authorized_fixtures(unseen, record, tmp_path / "out", "package", "wrong")
    with pytest.raises(PermissionError, match="clean revision"):
        authorized_fixtures(unseen, record, tmp_path / "out", "package", fingerprint(record))


def test_freeze_package_verifies_checkout_text():
    from experiments.product_independent_evaluation import verify_package

    assert len(verify_package()) == 64


def test_roster_rejects_corruption_and_distinct_shapes():
    from copy import deepcopy

    from experiments.product_independent_evaluation import parse_roster

    entries = [fixture.model_dump() for fixture in synthetic_fixtures()]
    roster = {"schema": "reviewer-product-cases-v2", "cases": entries}
    fixtures = parse_roster(roster)
    assert len({fixture.family for fixture in fixtures}) == 4
    assert len({tuple((task.app, tuple(task.needs)) for task in fixture.tasks)
                for fixture in fixtures}) == 4
    for change in (
        lambda cases: cases[0]["tasks"][0].update(needs=["audit"]),
        lambda cases: cases[0].update(permits=["sheets"]),
        lambda cases: cases[0]["criteria"].pop("recount"),
        lambda cases: cases[0]["faults"][0].update(task="fake-task"),
        lambda cases: cases[1].update(name=cases[0]["name"]),
        lambda cases: cases[0]["sources"]["stock"].update(units=True),
    ):
        broken = deepcopy(roster)
        change(broken["cases"])
        with pytest.raises(ValueError):
            parse_roster(broken)


def test_independent_outcome_truth_disagrees_with_incorrect_plan(tmp_path):
    from experiments.product_fixture import Fixture
    from experiments.product_fixture_runner import run_fixture

    baseline = synthetic_fixtures()[2].model_dump()
    # Source and runtime payload agree, but independently authored goals do not.
    baseline["criteria"]["welcome"]["fields"]["name"] = "Jordan"
    fixture = Fixture.model_validate(baseline)
    result = run_fixture(tmp_path / "bad-goal", fixture, RecoveryPolicy())
    assert result["states"]["welcome"] == "verified"
    assert not result["truth_by_task"]["welcome"] and result["truth_by_task"]["session"]
    assert not result["success"] and result["false_task_certifications"] == 1


def test_package_corruption_refuses_verification(tmp_path, monkeypatch):
    from dataclasses import asdict

    from experiments import product_independent_evaluation as launcher

    package = tmp_path / "package.json"
    data = {"version": "product-recovery-candidate-v3",
            "policies": {key: asdict(policy) for key, policy in launcher.ARMS.items()},
            "files": {"contract.md": "incorrect"}}
    package.write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "contract.md").write_text("changed", encoding="utf-8")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "PACKAGE", package)
    with pytest.raises(ValueError, match="Package file changed"):
        launcher.verify_package()


def test_google_profile_requires_explicit_account_and_owned_range():
    with pytest.raises(ValueError, match="explicit"):
        WorkspaceResources("mock-account", "report", "book", "Sheet!A1:B1", "primary")
    with pytest.raises(ValueError, match="two adjacent"):
        WorkspaceResources("mock-account", "report", "book", "Sheet!A1:B2", "calendar-id")


def test_correct_goal_requires_independently_certified_predecessor(tmp_path):
    from experiments.product_fixture import Fixture
    from experiments.product_fixture_runner import run_fixture

    data = synthetic_fixtures()[0].model_dump()
    # The independently authored requirement remains even if a planner omitted the edge.
    data["tasks"][1]["needs"] = []
    data["faults"][0]["evidence"] = "missing-marker"
    record = run_fixture(tmp_path / "gap", Fixture.model_validate(data), RecoveryPolicy("hypotheses"))
    assert record["states"] == {"recount": "uncertain", "audit": "verified"}
    assert record["truth_by_task"] == {"recount": True, "audit": True}
    assert record["uncertified_required"] == ["recount"]
    assert not record["success"] and record["intervention"]
    assert record["false_task_certifications"] == 1


@pytest.mark.parametrize(("field", "replacement", "reason"), [
    ("scheduled_faults", [{"task": "recount", "phase": "before"}], "asymmetric-fault-schedule"),
    ("fault_trace", [{"task": "recount", "actual_phase": "before", "scheduled_phase": "after",
                      "effect": "not-committed", "pass": "resume"}], "asymmetric-fault-timing-or-effect"),
    ("evidence_trace", [{"task": "recount", "pass": "resume", "delivery": "stale"}],
     "asymmetric-evidence-delivery"),
    ("edit_trace", [{"source": "stock", "boundary": "after-resume", "values": {"note": "different"}}],
     "asymmetric-source-edit-delivery"),
])
def test_exposure_mismatch_retains_safety_and_all_completed_counts(tmp_path, field, replacement, reason):
    from copy import deepcopy

    from experiments.product_fixture_runner import run_fixture

    case = synthetic_fixtures()[0]
    record = run_fixture(tmp_path / "fixture", case, RecoveryPolicy("hypotheses"))
    other = deepcopy(record)
    other[field] = replacement
    other["false_certification"] = True
    other["invalid_dependency_attempts"] = 1
    result = score([{"id": case.name, "family": case.family,
                     "runs": {"scoped": record, "whole": other, "equivalence": record}}])
    assert result["eligible"] == 0
    assert reason in result["exposure_mismatches"][case.name]
    assert result["safety"]["whole"]["false_certifications"] == 1
    assert result["safety"]["whole"]["invalid_dependent_attempts"] == 1
    assert result["all_completed_cells"]["both"] == 1
