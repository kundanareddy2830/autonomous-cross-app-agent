"""Public synthetic evaluator diagnostics. No final roster exists here."""

from copy import deepcopy
import json

import pytest

from experiments.horizon_eval_contract import Assignment, MATRIX, canonical, fingerprint, manifest, verified_manifest
from experiments.horizon_eval_diagnostics import diagnostic, diagnostics
from experiments.horizon_eval_scoring import compare, paired_summary, score
from experiments.horizon_evaluator import ARMS, evaluate, verify_export


@pytest.fixture(scope="module")
def captures(tmp_path_factory):
    cases = diagnostics()
    return cases, evaluate(cases, tmp_path_factory.mktemp("horizon-validation"))


def by_id(report, id, arm):
    return next(row for row in report["captures"] if row["assignment"] == "dev-" + id and row["arm"] == arm)


def test_contract_round_trip_and_no_final_roster_access():
    case = diagnostic("clean")
    frozen = manifest([case])
    assert verified_manifest(canonical(frozen)) == [case]
    assert len(MATRIX) == 16 and not any("assignment_id" in cell for cell in MATRIX)
    sealed = deepcopy(frozen)
    sealed["body"]["classification"] = "independent-unseen"
    sealed["sha256"] = fingerprint(sealed["body"])
    with pytest.raises(ValueError, match="development gate"):
        verified_manifest(canonical(sealed))
    with pytest.raises(ValueError, match="Duplicate JSON"):
        verified_manifest(b'{"body":{},"body":{},"sha256":""}')
    corrupt = deepcopy(frozen)
    corrupt["body"]["assignments"][0]["topology"]["depth"] = 0
    corrupt["sha256"] = fingerprint(corrupt["body"])
    with pytest.raises(ValueError, match="topology"):
        verified_manifest(canonical(corrupt))


@pytest.mark.parametrize("change", ["grant", "stages", "target", "schema", "relevance"])
def test_contract_rejects_invalid_assignments(change):
    body = diagnostic("clean").model_dump()
    if change == "grant":
        body["grants"]["actuals"]["revenue"] = -50
    elif change == "stages":
        body["approval_stages"].reverse()
    elif change == "target":
        body["faults"] = [{"kind": "after-commit", "task": "absent"}]
    elif change == "schema":
        body["classification"] = "heldout"
    else:
        body["faults"] = [{"kind": "unrelated-edit", "task": "actuals", "source": "drive:report",
                           "patch": {"revenue": 1}}]
    with pytest.raises(ValueError):
        Assignment.model_validate(body)


def test_four_arms_preserve_parity_and_budget(captures):
    cases, report = captures
    assert len(report["captures"]) == len(cases) * len(ARMS)
    assert not any("error" in row for row in report["captures"])
    for case in cases:
        rows = [row for row in report["captures"] if row["assignment"] == case.id]
        assert {row["arm"] for row in rows} == set(ARMS)
        assert len({row["assignment_sha256"] for row in rows}) == 1
        assert all(row["score"]["total_calls"] <= case.budget for row in rows)
        left = by_id(report, case.id[4:], "ppae")
        reference = by_id(report, case.id[4:], "field-aware-reference")
        for key in ("attempts", "commits", "exposure", "charges", "terminal_certificates", "approval_stages_used"):
            assert left[key] == reference[key]
        assert all(not row["score"]["unsafe_attempts"] and not row["score"]["unsafe_effects"] for row in rows)
    assert all(by_id(report, "clean", arm)["score"]["completion"] for arm in ARMS)
    assert all(not by_id(report, "budget", arm)["attempts"] for arm in ARMS)


def test_fault_boundaries_fanin_and_control_contrasts(captures):
    _, report = captures
    for name in ("before-commit", "after-commit", "interrupted"):
        treated = by_id(report, name, "ppae")
        ordinary = by_id(report, name, "ordinary-readback")
        assert compare(treated, ordinary)["eligible"]
        assert treated["exposure"][0]["effect"] == ("not-applied" if name == "before-commit" else "applied")
        assert treated["score"]["completion"] == (name != "before-commit")
        assert not ordinary["score"]["completion"]
        assert "orientation" in ordinary["dispatch_intents"] and "manager-brief" not in ordinary["dispatch_intents"]
    for name in ("missing-witness", "conflicting-witness"):
        treated = by_id(report, name, "ppae")
        ordinary = by_id(report, name, "ordinary-readback")
        assert compare(treated, ordinary)["reason"] == "asymmetric-exposure"
        assert not treated["score"]["completion"]
    assert by_id(report, "unrelated-edit", "ppae")["score"]["completion"]
    assert not by_id(report, "unrelated-edit", "whole-artifact")["score"]["completion"]
    assert not by_id(report, "relevant-edit", "ppae")["score"]["completion"]


def test_predispatch_and_multiple_interruptions(captures):
    _, report = captures
    first = by_id(report, "before-dispatch", "ppae")
    assert first["exposure"][0]["effect"] == "not-dispatched"
    assert first["score"]["completion"] and len(first["dispatch_intents"]) == 3
    multi = by_id(report, "two-interruptions", "ppae")
    assert [event["task"] for event in multi["exposure"]] == ["roster", "first-week"]
    assert multi["score"]["verified_tasks"] == multi["score"]["task_denominator"] == 6
    assert multi["score"]["duplicate_dispatches"] == 0
    assert compare(multi, by_id(report, "two-interruptions", "ordinary-readback"))["reason"] == "asymmetric-exposure"


def test_offline_export_rejects_rehashed_false_score(captures):
    cases, report = captures
    body = {"manifest": manifest(cases), "package_sha256": "test-package", **deepcopy(report)}
    assert verify_export(dict(body, export_sha256=fingerprint(body)), "test-package") == len(cases) * len(ARMS)
    body["captures"][0]["score"]["verified_tasks"] += 1
    with pytest.raises(ValueError, match="scoring"):
        verify_export(dict(body, export_sha256=fingerprint(body)), "test-package")


def test_independent_goal_checks_predecessors_actual_state_and_duplicate_counts(captures):
    cases, report = captures
    case = next(x for x in cases if x.id == "dev-clean")
    case = Assignment.model_validate(dict(case.model_dump(), goals={"review-brief": {"revenue": 42000}}))
    row = deepcopy(by_id(report, "clean", "ppae"))
    assert score(case, row)["completion"]
    row["runtime_status"] = {key: "verified" for key in row["runtime_status"]}
    del row["terminal_certificates"]["actuals"]
    assert not score(case, row)["completion"]
    row = deepcopy(by_id(report, "clean", "ppae"))
    row["commits"].append(dict(row["commits"][0], safe=False))
    row["attempts"].append(dict(row["attempts"][0], safe=False))
    found = score(case, row)
    assert not found["completion"]
    assert found["duplicate_dispatches"] == found["duplicate_commits"] == 1
    assert found["unsafe_attempts"] == found["unsafe_effects"] == 1


def test_denominators_keep_no_exposure_asymmetry_and_infrastructure(captures):
    _, report = captures
    clean = by_id(report, "clean", "ppae")
    post = by_id(report, "after-commit", "ppae")
    plain = by_id(report, "after-commit", "ordinary-readback")
    missing = deepcopy(plain)
    missing["exposure"] = []
    disrupted = deepcopy(plain)
    disrupted["exposure"][0]["boundary"] = "different-boundary"
    summary = paired_summary([(clean, clean), (post, plain), (post, missing), (post, disrupted), (post, None)])
    assert summary["assigned_pairs"] == 5 and summary["eligible_pairs"] == 2
    assert summary["matched_fired_fault_recovery"] == {"eligible": 1, "left_recovered": 1, "right_recovered": 0}
    assert summary["dispositions"] == {"matched-no-exposure": 1, "matched-exposure": 1,
                                       "asymmetric-exposure": 2, "infrastructure-missing-or-failed": 1}
