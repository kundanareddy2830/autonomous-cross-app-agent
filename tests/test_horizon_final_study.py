"""Test the final-study boundary using public synthetic data only."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pytest

from experiments.horizon_eval_diagnostics import diagnostic
from experiments.horizon_final_study import (
    audit_capture, flush_json, journal, public_self_check, verify_results,
)
from experiments import horizon_final_contract as contract


@pytest.fixture(scope="module")
def public_capture(tmp_path_factory):
    output = tmp_path_factory.mktemp("final-public") / "study"
    result = public_self_check(output, "public-test")
    assert result["status"] == "complete" and result["captured"] == 4
    return output, result


def test_public_final_study_has_only_synthetic_fixtures(public_capture):
    output, result = public_capture
    config = contract.parse((output / "configuration.json").read_bytes())
    assert config["classification"] == "public-synthetic"
    assert result["comparisons"]["ordinary-readback"]["paired_cells"]["left_only"] == 1
    assert result["comparisons"]["field-aware-reference"]["paired_cells"]["both"] == 1


def test_false_certificate_and_operation_mismatch_are_rejected(public_capture, tmp_path):
    import shutil

    output, _ = public_capture
    case = diagnostic("final-launcher-public-check", fault={"kind": "after-commit", "task": "actuals"})
    directory = tmp_path / "copied"
    shutil.copytree(output / "000-0", directory)
    original = contract.parse((directory / "capture.json").read_bytes())
    invalid = dict(original, terminal_certificates={})
    with pytest.raises(ValueError, match="Certificate"):
        audit_capture(case, "ppae", invalid, directory)
    with sqlite3.connect(directory / "run.sqlite") as conn:
        conn.execute("UPDATE horizon_intents SET operation='foreign' WHERE target LIKE 'sheets:%'")
    with pytest.raises(ValueError, match="operation identity"):
        audit_capture(case, "ppae", original, directory)


def test_unsealed_partial_slot_is_missing_from_paired_denominator(tmp_path):
    output = tmp_path
    case = diagnostic("partial")
    config = {"classification": "public-synthetic"}
    flush_json(output / "configuration.json", config)
    journal(output, {"event": "opened", "configuration_sha256": contract.fingerprint(config)})
    journal(output, {"event": "started", "slot": "000-0"})
    summary = verify_results(output, [case], config)
    assert summary["status"] == "incomplete" and summary["captured"] == 0
    assert summary["inventory"][0]["status"] == "interrupted-unsealed"
    assert summary["comparisons"]["ordinary-readback"]["eligible_pairs"] == 0
    assert summary["partial_audits"]["000-0"]["safety_certified"] is False


@pytest.mark.parametrize("mode", ["interrupted", "error", "unsafe-error"])
def test_partial_audit_preserves_durable_effects_and_charges(public_capture, tmp_path, mode):
    import shutil

    src, _ = public_capture
    case = diagnostic("final-launcher-public-check", fault={"kind": "after-commit", "task": "actuals"})
    config = {"classification": "public-synthetic"}
    directory = tmp_path / "000-0"
    sealed_error = mode != "interrupted"
    shutil.copytree(src / "000-0", directory)
    if mode == "unsafe-error":
        trace = directory / "effects.jsonl"
        raw = trace.read_bytes().splitlines()
        entry = contract.parse(raw[0])
        entry["detail"]["safe"] = False
        raw[0] = contract.canonical(entry)
        trace.write_bytes(b"\n".join(raw) + b"\n")
    (directory / "capture.json").unlink()
    flush_json(tmp_path / "configuration.json", config)
    journal(tmp_path, {"event": "opened", "configuration_sha256": contract.fingerprint(config)})
    journal(tmp_path, {"event": "started", "slot": "000-0"})
    if sealed_error:
        flush_json(directory / "capture.json", {"assignment": case.id, "arm": "ppae",
                   "assignment_sha256": contract.fingerprint(case.model_dump()), "error": "SyntheticFailure"})
        journal(tmp_path, {"event": "captured", "slot": "000-0",
                           "sha256": contract.digest((directory / "capture.json").read_bytes())})
    else:
        with (tmp_path / "journal.jsonl").open("ab") as stream:
            stream.write(b'{"event":"captur')
    summary = verify_results(tmp_path, [case], config)
    partial = summary["partial_audits"]["000-0"]
    assert summary["status"] == {"error": "infrastructure-failure", "unsafe-error": "safety-stop",
                                 "interrupted": "incomplete"}[mode]
    assert summary["journal_torn_tail"] is not sealed_error
    assert partial["completion"] is None and not partial["safety_certified"]
    assert len(partial["attempts"]) == len(partial["provider_effects"]) == len(partial["durable_intents"]) == 3
    assert partial["charges"]["mutation"] == 3 and partial["charges"]["verification"] > 0
    pair = summary["comparisons"]["ordinary-readback"]
    assert pair["assigned_pairs"] == 1 and pair["eligible_pairs"] == 0


def test_authorization_precedes_any_roster_read(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    auth = tmp_path / "authorization.json"
    roster = tmp_path / "reviewer-roster.json"
    record = {"version": "horizon-final-v1", "permission": "execute-independent-study-once",
              "revision": "a" * 40, "package_sha256": "b" * 64, "roster_sha256": "c" * 64,
              "roster_path": str(roster), "output_path": str(tmp_path / "fresh"),
              "freeze_reference": "Synthetic freeze", "owner_reference": "Synthetic owner test",
              "custody_reference": "Synthetic custody test",
              "frozen_at": "2026-12-01T00:00:00Z", "sealed_at": "2026-12-02T00:00:00Z",
              "authorized_at": "2026-12-03T00:00:00Z", "expires_at": "2026-12-08T00:00:00Z"}
    flush_json(auth, record)
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    monkeypatch.setattr(contract, "clean_revision", lambda root: "a" * 40)
    monkeypatch.setattr(contract, "verify_package", lambda root: {"sha256": "b" * 64})
    with pytest.raises(ValueError, match="Authorization SHA"):
        contract.authorize(root, auth, "bad", now=now)
    grant, bound, _ = contract.authorize(root, auth, contract.digest(auth.read_bytes()), now=now)
    assert bound == roster and not roster.exists()
    with pytest.raises(ValueError, match="expiry"):
        contract.authorize(root, auth, contract.digest(auth.read_bytes()), now=datetime(2026, 12, 9, tzinfo=timezone.utc))
    roster.write_bytes(b'{"dev-only":"fixture"}')
    with pytest.raises(ValueError, match="Roster SHA"):
        contract.load_roster(bound, grant)
    with pytest.raises(ValueError, match="outside"):
        contract.external(root / "unseen.json", root)
