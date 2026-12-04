from backend.product.provider import Observation
from backend.product.recovery import RecoveryPolicy
from experiments.product_recovery_development import CASES, POLICIES, run_case


def test_matched_evidence_and_identity_boundaries(tmp_path):
    cases = {case.name: case for case in CASES}
    selected = ("calendar-after-short", "calendar-replacement", "sheets-after-short", "unrelated-source-edit")
    rows = {name: {case: run_case(tmp_path / f"{name}-{case}", cases[case], policy) for case in selected}
            for name, policy in POLICIES.items()}
    assert rows["provider_scoped"]["calendar-after-short"]["success"]
    assert rows["set_based_scoped"]["calendar-after-short"]["success"]
    assert not rows["ack_scoped"]["calendar-after-short"]["success"]
    assert rows["calendar_id_scoped"]["calendar-replacement"]["false_certification"]
    assert rows["calendar_id_scoped"]["calendar-replacement"]["invalid_dependency_attempts"] == 1
    assert not rows["provider_scoped"]["calendar-replacement"]["certified"]
    assert not rows["provider_scoped"]["sheets-after-short"]["certified"]
    assert rows["provider_scoped"]["unrelated-source-edit"]["success"]
    assert not rows["provider_whole"]["unrelated-source-edit"]["success"]
    assert all(not result["duplicate_attempts"] for group in rows.values() for result in group.values())


def test_conflicting_marker_is_rejected_even_after_acknowledgment():
    wrong = Observation("calendar:stable", 3, {"period": "Q4"}, "different")
    for policy in {RecoveryPolicy(), RecoveryPolicy("acknowledgment"), RecoveryPolicy("hypotheses")}:
        assert not policy.confirms(wrong, target="calendar:stable", operation="expected",
                                   expected={"period": "Q4"}, acknowledged=True)
