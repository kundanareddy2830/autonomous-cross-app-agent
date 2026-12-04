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


def test_content_does_not_imply_attribution_and_safe_rules_are_equivalent():
    from itertools import product

    from backend.product.recovery import content_matches

    target, operation, account = "calendar:event", "expected", "tenant"
    payload = {"period": "Q4"}
    candidate = RecoveryPolicy()
    set_based = RecoveryPolicy("hypotheses")
    missing = Observation(target, 1, payload, account_id=account)
    assert content_matches(missing, account_id=account, target=target, expected=payload)
    assert not candidate.confirms(missing, account_id=account, target=target, operation=operation,
                                  expected=payload, acknowledged=False)
    for marker, same_account, fresh, eligible, ack, same_target, same_content in product(
        (None, operation, "different"), *[(False, True)] * 6
    ):
        read = Observation(target if same_target else "other", 1,
                           payload if same_content else {"period": "Q3"}, marker,
                           account if same_account else "other", fresh, eligible)
        args = dict(target=target, operation=operation, expected=payload, acknowledged=ack, account_id=account)
        assert candidate.confirms(read, **args) == set_based.confirms(read, **args)
        if not (same_account and fresh and same_target and same_content):
            assert not candidate.confirms(read, **args)
        if marker and not eligible:
            assert not candidate.confirms(read, **args)


def test_copy_detection_cannot_be_inferred_from_equal_public_observations(tmp_path):
    from experiments.product_marker_sensitivity import CASES as MARKER_CASES

    cases = {case.name: case for case in MARKER_CASES}
    for name, policy in (("provider", RecoveryPolicy()), ("set", RecoveryPolicy("hypotheses"))):
        blocked = run_case(tmp_path / (name + "-known"), cases["known-copy"], policy)
        hidden = run_case(tmp_path / (name + "-hidden"), cases["undetectable-copy"], policy)
        assert not blocked["certified"] and not blocked["invalid_dependency_attempts"]
        assert hidden["false_certification"] and hidden["invalid_dependency_attempts"] == 1
