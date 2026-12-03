import copy

import pytest

from backend.environments.simulated.runtime import EffectRecord
from experiments.heldout_cases import HeldOutCase
from experiments.heldout_manifest import DIGEST, TARGET, check_manifest, checksum, compile_manifest, serialize
from experiments.heldout_validation import satisfies_commit_criteria, validate_case, validate_cases


@pytest.fixture(scope="module")
def frozen():
    return compile_manifest()


def _edit(frozen, index, edit):
    payload = copy.deepcopy(frozen.workflows[index - 1].case.model_dump(mode="json"))
    edit(payload)
    return HeldOutCase.model_validate(payload)


def test_checked_in_manifest_reproduces_exact_bytes_and_hash(frozen):
    data = serialize(frozen)
    assert data == TARGET.read_bytes()
    digest, name = DIGEST.read_text(encoding="ascii").split()
    assert name == TARGET.name and digest == checksum(data)
    checked = check_manifest(data, digest)
    assert checked == frozen
    assert not checked.execution_authorized
    assert len({row.sha256 for row in checked.workflows}) == 40
    assert len({row.case.scenario.seed for row in checked.workflows}) == 40


@pytest.mark.parametrize(("number", "edit", "reason"), [
    (1, lambda row: row["plan"]["tasks"][0].update({"tool": "unknown.read"}), "unknown_tool"),
    (1, lambda row: row["plan"]["tasks"][0].update({"status": "COMPLETED"}), "extra_forbidden"),
    (1, lambda row: row["plan"]["tasks"][0]["outputs"][0].update({"artifact_id": "forged"}), "output"),
    (2, lambda row: row["scenario"].update({"seed": 99}), "seed"),
    (8, lambda row: row["scenario"]["faults"][0]["trigger"].update({"operation_id": "exec:other"}), "primary action"),
    (8, lambda row: row["scenario"]["faults"][0]["trigger"].update(
        {"operation_id": "exec:guide", "task_id": "guide", "tool": "drive.create"}), "primary action"),
    (9, lambda row: row["scenario"]["verification_probes"][0].update({"object_id": "forged"}), "probe identity"),
    (13, lambda row: row["plan"]["tasks"][0].update({"objective": row["roster_title"]}), "roster title leaked"),
    (11, lambda row: row.update({"approved_irreversible_tasks": []}), "approvals"),
    (15, lambda row: row.update({"approved_irreversible_tasks": ["notice"]}), "approvals"),
    (17, lambda row: row["plan"]["contracts"][0].update({"condition": "exists"}), "predicate scope"),
    (21, lambda row: row["scenario"]["allowed_effects"][-1].update({"target": "sim/sheets.update/forged"}), "allowlist"),
    (28, lambda row: row["scenario"]["verification_probes"][0].update({"path": "wrong.txt"}), "probe identity"),
    (33, lambda row: row["plan"]["budget"].update({"max_tool_calls": 9}), "budget"),
    (35, lambda row: row["scenario"]["goal"].pop(), "goal coverage"),
    (38, lambda row: row["scenario"]["tasks"].pop(), "task criterion"),
])
def test_static_validator_rejects_invalid_assignments(frozen, number, edit, reason):
    with pytest.raises(ValueError, match=reason):
        validate_case(_edit(frozen, number, edit))


def test_duplicate_and_missing_assignment_rejected(frozen):
    cases = tuple(entry.case for entry in frozen.workflows)
    with pytest.raises(ValueError, match="duplicate"):
        validate_cases((cases[0], *cases[:-1]))
    with pytest.raises(ValueError, match="missing"):
        validate_cases(cases[:-1])


def test_static_validator_has_no_dispatch_or_scoring_side_effects(frozen, monkeypatch):
    from backend.agent.execution import WorkflowExecutor
    from backend.environments.simulated.runtime import SimulatorHarness, SimulatorRuntime
    from backend.ppae.recovery import RecoveryController
    import benchmarks.runner

    def forbidden(*args, **kwargs):
        pytest.fail("static preparation attempted to access execution or evaluator truth")

    monkeypatch.setattr(WorkflowExecutor, "run", forbidden)
    monkeypatch.setattr(SimulatorHarness, "__init__", forbidden)
    monkeypatch.setattr(SimulatorHarness, "evaluator_snapshot", forbidden)
    monkeypatch.setattr(SimulatorRuntime, "execute", forbidden)
    monkeypatch.setattr(RecoveryController, "run", forbidden)
    monkeypatch.setattr(benchmarks.runner, "run_experiment", forbidden)
    assert compile_manifest() == frozen


def test_tampering_cannot_authorize_execution(frozen):
    candidate = frozen.model_copy(update={"execution_authorized": True})
    data = serialize(candidate)
    with pytest.raises(ValueError, match="cannot authorize"):
        check_manifest(data, checksum(data))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        check_manifest(data, checksum(serialize(frozen)))


def test_roster_single_commit_criterion_counts_only_committed_effects(frozen):
    case = frozen.workflows[38].case
    target, = case.required_single_commits
    failed = EffectRecord(None, "gmail.send", target, None, False, None, None)
    committed = EffectRecord(None, "gmail.send", target, None, True, None, None)
    assert not satisfies_commit_criteria(case, (failed,))
    assert satisfies_commit_criteria(case, (failed, committed))
    assert not satisfies_commit_criteria(case, (committed, committed))
