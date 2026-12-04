from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.error import HTTPError

import pytest

from experiments.live_workspace_comparison import (
    ARMS, GoogleHTTP, Trial, check_approval, load_guard, preflight, run_trial, validate_profile,
)


def profile():
    return {"subject": "mock-subject", "report_id": "report", "spreadsheet_id": "book",
            "sheet_title": "Sandbox", "sheet_id": 123, "calendar_id": "calendar",
            "exclusive_writer": True, "expected_source": {"period": "Q4", "revenue": 42},
            "event": {"summary": "Mock review", "start": "2026-12-15T10:00:00Z",
                      "end": "2026-12-15T11:00:00Z"}, "call_budget": 6,
            "trials": [asdict(Trial(arm, fault, index, f"{index:032x}"))
                       for index, (arm, fault) in enumerate(
                           ((arm, fault) for fault in ("clean", "after-commit", "before-commit")
                            for arm in ARMS), start=1)]}


class MockGoogle:
    def __init__(self, config):
        self.config = config
        self.writes = []
        self.events = {}
        self.cells = []

    def request(self, method, path, body=None):
        if path.endswith("?alt=media"):
            return self.config["expected_source"]
        if "?fields=" in path:
            return {"sheets": [{"properties": {"sheetId": 123, "title": "Sandbox"}}]}
        if method == "GET" and "/values/" in path:
            return {"values": [self.cells]}
        if method == "POST":
            self.writes.append(path)
            if path.endswith(":batchUpdate"):
                cells = body["requests"][0]["updateCells"]["rows"][0]["values"]
                self.cells = [next(iter(cell["userEnteredValue"].values())) for cell in cells]
            else:
                assert path.endswith("?sendUpdates=none") and "attendees" not in body
                self.events[body["id"]] = dict(body, status="confirmed")
            return {}
        event = self.events.get(path.rsplit("/", 1)[-1])
        if event is None:
            raise HTTPError(path, 404, "absent", {}, None)
        return event


def test_approval_binds_destination_and_refuses_wrong_subject(tmp_path):
    record = tmp_path / "approval.json"
    output = tmp_path / "new-results"
    record.write_text(json.dumps({"kind": "project-owner-live-conformance",
                                  "owner_reference": "synthetic unit test",
                                  "destination": str(output.resolve())}), encoding="utf-8")
    with pytest.raises(PermissionError, match="fingerprint"):
        check_approval(record, "invalid", output)
    with pytest.raises(PermissionError, match="scope"):
        check_approval(record, sha256(record.read_bytes()).hexdigest(), tmp_path / "different")
    with pytest.raises(PermissionError, match="account"):
        GoogleHTTP("mock-token", "approved", sender=lambda req, timeout: b'{"sub":"different"}')


def test_preflight_does_not_write_and_rejects_occupied_targets():
    config = profile()
    trials = validate_profile(config)
    api = MockGoogle(config)
    preflight(api.request, config, trials)
    assert not api.writes
    api.cells = ["occupied"]
    with pytest.raises(PermissionError, match="occupied"):
        preflight(api.request, config, trials)
    api.cells = ['=""']
    with pytest.raises(PermissionError, match="occupied"):
        preflight(api.request, config, trials)
    with pytest.raises(PermissionError, match="single-writer"):
        validate_profile(dict(config, exclusive_writer=False))


def test_mock_atomic_fault_is_after_provider_commit_and_precommit_never_writes():
    config = profile()
    for trial in (t for t in validate_profile(config) if t.arm == "ppae-atomic"):
        api = MockGoogle(config)
        events = []
        row = run_trial(api.request, config, trial, b"x" * 32, None, events.append)
        assert row["completion"] == (trial.fault != "before-commit")
        assert row["tool_calls"] <= config["call_budget"]
        assert not row["unsafe_dependent_effect"]
        if trial.fault == "after-commit":
            assert len(api.cells) == 3 and len(api.writes) == 2
            assert any(e.get("phase") == "after-accepted-response" for e in events)
        elif trial.fault == "before-commit":
            assert not api.writes


def test_official_guard_full_mock_comparison():
    location = os.environ.get("PPAE_TEST_OFFICIAL_LIMBO")
    if not location:
        pytest.skip("Pinned external LIMBO checkout was not supplied")
    guard_type = load_guard(Path(location))
    config = profile()
    outputs = {}
    for trial in validate_profile(config):
        api = MockGoogle(config)
        outputs[trial.arm, trial.fault] = run_trial(api.request, config, trial, b"x" * 32,
                                                   guard_type, lambda e: None)
    assert all(row["completion"] == (fault == "clean" or (fault == "after-commit" and arm != "limbo-normal"))
               for (arm, fault), row in outputs.items())
    assert all(row["sheet_attempts"] == 1 and not row["unsafe_dependent_effect"] for row in outputs.values())
    for fault in ("clean", "after-commit", "before-commit"):
        ppae = outputs["ppae-atomic", fault]
        enhanced = outputs["limbo-atomic", fault]
        for metric in ("completion", "recovery", "tool_calls", "verification_calls", "calendar_attempts"):
            assert ppae[metric] == enhanced[metric]
