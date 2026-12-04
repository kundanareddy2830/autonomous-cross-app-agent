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
from experiments.product_recovery_development import CALENDAR, Case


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
    report = evaluate([("synthetic", Case("edit", goal=CALENDAR, edit="note")),
                       ("synthetic", Case("normal", goal=CALENDAR, outcome="none"))], output)
    assert report["eligible"] == 1 and report["paired_difference"] == 1
    assert report["equivalence_discrepancies"] == 0
    assert report["dispositions"] == {"edit": "eligible", "normal": "matched-no-exposure"}
    rows = {arm: json.loads((output / "edit" / f"{arm}.json").read_text()) for arm in report["safety"]}
    missing = score([{"id": "edit", "edit": "note", "family": "synthetic",
                      "runs": dict(rows, whole=None)}])
    assert missing["dispositions"]["edit"] == "missing-infrastructure-run"
    rows["whole"]["fault_fired"] = False
    asymmetric = score([{"id": "edit", "edit": "note", "family": "synthetic", "runs": rows}])
    assert asymmetric["dispositions"]["edit"] == "asymmetric-fault"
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
