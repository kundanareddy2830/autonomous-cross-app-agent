from datetime import UTC, datetime

import pytest

from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import FaultKind, SimulatorHarness
from backend.state.records import EffectVerification
from backend.state.schemas import ArtifactPresence, OperationIdentity, Task, ToolOutcomeStatus, ToolRequest, Workflow
from backend.state.store import StateStore
from experiments.simulator_demo import run_demo


class Session:
    def __init__(self, directory, *, seed=0, harness=None, grants=None, effect_verifier=None):
        directory.mkdir(exist_ok=True)
        self.harness = harness or SimulatorHarness(directory, seed=seed)
        self.store = StateStore(directory / "run.sqlite", effect_verifier=effect_verifier)
        self.registry = simulator_registry()
        self.runtime = self.harness.runtime(self.store, grants=(
            frozenset(grants) if grants is not None else frozenset(
                f"sim.{app}.{mode}" for app in ("drive", "sheets", "calendar", "gmail", "files", "python")
                for mode in ("read", "write")
            )
        ))
        self.calls = 0

    def identity(self, tool, *, key=None):
        self.calls += 1
        workflow_id = f"call-{self.calls}"
        spec = self.registry.resolve(tool)
        self.store.create_workflow(Workflow(
            id=workflow_id, goal=f"Test {tool}", budget={"max_tool_calls": 3},
            tasks=(Task(
                id="action", objective=tool, tool=tool, risk=spec.risk, reversibility=spec.reversibility,
            ),),
        ))
        return OperationIdentity(
            workflow_id=workflow_id, task_id="action", logical_operation_id="op", attempt=1, idempotency_key=key,
        )

    def prepare(self, tool, *, key=None, **args):
        return self.runtime.prepare_intent(self.identity(tool, key=key), tool, args)

    def run(self, tool, *, fault=None, key=None, **args):
        request = self.prepare(tool, key=key, **args)
        if fault is not None:
            self.harness.inject_fault(request.operation, fault)
        return self.runtime.execute(request)


@pytest.fixture
def session(tmp_path):
    return Session(tmp_path)


def only(result):
    assert result.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS
    artifact, = result.artifacts
    evidence, = result.outcome.observations
    assert evidence.artifact.artifact_id == artifact.id
    assert evidence.observed_values == artifact.fields
    return artifact


def test_same_seed_replays_and_reset_restores_fixtures(tmp_path):
    first = Session(tmp_path / "first", seed=9)
    second = Session(tmp_path / "second", seed=9)
    different = Session(tmp_path / "third", seed=10)
    initial = first.harness.evaluator_snapshot()
    assert initial == second.harness.evaluator_snapshot()
    assert initial != different.harness.evaluator_snapshot()
    for current in (first, second):
        only(current.run("drive.create", creation_key="memo", title="Memo", text="fixture"))
        only(current.run("files.write", path="reports/temporary.txt", text="temp"))
    assert first.harness.evaluator_snapshot() == second.harness.evaluator_snapshot()
    assert first.harness.evaluator_effects() == second.harness.evaluator_effects()
    first.harness.reset()
    assert first.harness.evaluator_snapshot() == initial
    assert first.harness.evaluator_effects() == ()
    with pytest.raises(RuntimeError, match="session was reset"):
        first.prepare("drive.read", object_id="drive-report")
    resumed = Session(tmp_path / "reset", harness=first.harness)
    assert resumed.run("files.list", directory="reports").outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE


def test_drive_create_search_update_read_delete(session):
    created = only(session.run("drive.create", creation_key="memo", title="Memo", text="old"))
    matches = only(session.run("drive.search", query="mEmO"))
    assert matches.fields["matches"] == [{"id": created.id, "title": "Memo"}]
    updated = only(session.run("drive.update", object_id=created.id, expected_version=1, text="new"))
    assert updated.id == created.id
    assert updated.version == "2"
    assert updated.fingerprint != created.fingerprint
    assert updated.fields["title"] == created.fields["title"]
    assert only(session.run("drive.read", object_id=created.id)).fields["text"] == "new"
    with pytest.raises(ValueError, match="effect target has an unresolved dispatch"):
        session.run("drive.update", object_id=created.id, expected_version=1, text="wrong")
    wrong_revision = session.run("drive.update", object_id=created.id, expected_version=99, text="wrong")
    assert wrong_revision.outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE
    deleted = session.run("drive.delete", object_id=created.id, expected_version=2)
    assert deleted.outcome.observations[0].presence is ArtifactPresence.MISSING
    assert session.run("drive.read", object_id=created.id).artifacts == ()


def test_sheets_preserve_values_and_cross_application_references(session):
    sheet = only(session.run(
        "sheets.create", creation_key="numbers", title="Numbers",
        rows=[{"label": "total", "value": 30}], source_ids=["drive-report"],
    ))
    changed = only(session.run("sheets.update", object_id=sheet.id, expected_version=1, rows=[{"value": 31}]))
    assert changed.version == "2"
    read = only(session.run("sheets.read", object_id=sheet.id))
    assert read.fields["rows"] == [{"value": 31}]
    assert read.fields["source_ids"] == ["drive-report"]
    bad = session.run("sheets.create", creation_key="bad", title="Broken", rows=[], source_ids=["missing"])
    assert bad.outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE


def test_calendar_creation_update_read_and_cancel(session):
    created = only(session.run(
        "calendar.create", creation_key="review", title="Review", start_at="2026-12-15T10:00:00Z",
    ))
    changed = only(session.run("calendar.update", object_id=created.id, expected_version=1, title="New review"))
    canceled = only(session.run("calendar.cancel", object_id=changed.id, expected_version=2))
    assert canceled.version == "3"
    read = only(session.run("calendar.read", object_id=created.id))
    assert (read.fields["title"], read.fields["status"]) == ("New review", "canceled")


def test_gmail_draft_send_search_and_read(session):
    draft = only(session.run(
        "gmail.draft", creation_key="hello", title="Hello", recipients=["x@example.test"], body="Memo",
    ))
    assert draft.fields["status"] == "draft"
    sent = only(session.run("gmail.send", object_id=draft.id))
    assert sent.fields["status"] == "sent"
    assert only(session.run("gmail.search", query="memo")).fields["matches"][0]["id"] == draft.id
    assert only(session.run("gmail.read", object_id=sent.id)).fields["status"] == "sent"
    assert sum(item.committed for item in session.harness.evaluator_effects() if item.tool == "gmail.send") == 1


@pytest.mark.parametrize("path", ["../outside.txt", "c:/outside.txt", "/outside.txt", "dir\\..\\outside", "a:stream", "nul"])
def test_files_reject_escape_and_windows_special_paths(session, path):
    result = session.run("files.write", path=path, text="blocked")
    assert result.outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE
    assert session.harness.evaluator_effects()[-1].committed is False


def test_isolated_files_round_trip_and_list(session):
    created = only(session.run("files.write", path="reports/review.txt", text="Quarterly\r\nreview"))
    observed = only(session.run("files.read", path="reports/review.txt"))
    assert observed.fields["text"] == "Quarterly\r\nreview"
    assert observed.fingerprint == created.fingerprint
    assert only(session.run("files.list", directory="reports")).fields["paths"] == ["reports/review.txt"]
    assert created.version == "1"


def test_file_capability_does_not_follow_symlink(tmp_path, session):
    outside = tmp_path / "outside.txt"
    outside.write_text("untouched", encoding="utf-8")
    root, = tmp_path.glob("sim-world-*")
    try:
        (root / "escape.txt").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are unavailable to this user")
    assert session.run("files.write", path="escape.txt", text="blocked").outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE
    assert outside.read_text(encoding="utf-8") == "untouched"


def test_file_capability_rejects_hardlink_to_outside_fixture(tmp_path, session):
    outside = tmp_path / "outside.txt"
    outside.write_text("untouched", encoding="utf-8")
    root, = tmp_path.glob("sim-world-*")
    (root / "linked.txt").hardlink_to(outside)
    result = session.run("files.write", path="linked.txt", text="blocked")
    assert result.outcome.status is ToolOutcomeStatus.CONFIRMED_FAILURE
    assert outside.read_text(encoding="utf-8") == "untouched"


def test_authorization_and_durable_intent_precede_dispatch(tmp_path):
    session = Session(tmp_path, grants={"sim.drive.read"})
    identity = session.identity("drive.create")
    with pytest.raises(PermissionError, match="capability"):
        session.runtime.prepare_intent(identity, "drive.create", {"creation_key": "bad", "title": "No", "text": ""})
    assert not session.store.intent_history(identity.workflow_id)
    read = session.identity("drive.read")
    with pytest.raises(ValueError, match="durable intent"):
        session.runtime.execute(ToolRequest(operation=read, tool="drive.read", arguments={"object_id": "drive-report"}))
    assert not session.store.attempt_history(read.workflow_id)
    assert not session.harness.evaluator_effects()


@pytest.mark.parametrize("fault,status", [
    (FaultKind.TRANSIENT, ToolOutcomeStatus.CONFIRMED_FAILURE),
    (FaultKind.TIMEOUT_BEFORE_COMMIT, ToolOutcomeStatus.UNKNOWN),
    (FaultKind.TIMEOUT_AFTER_COMMIT, ToolOutcomeStatus.UNKNOWN),
])
def test_fault_commit_status_is_private_and_unknown_blocks_repeat(session, fault, status):
    draft = only(session.run("gmail.draft", creation_key="notice", title="Notice", recipients=["x@example.test"], body="Test"))
    request = session.prepare("gmail.send", key="notice-send", object_id=draft.id)
    session.harness.inject_fault(request.operation, fault)
    result = session.runtime.execute(request)
    assert result.outcome.status is status
    assert result.outcome.observations == result.artifacts == ()
    log = session.harness.evaluator_effects()[-1]
    assert log.committed is (fault is FaultKind.TIMEOUT_AFTER_COMMIT)
    retry = request.model_copy(update={"operation": request.operation.model_copy(update={"attempt": 2})})
    if status is ToolOutcomeStatus.UNKNOWN:
        with pytest.raises(ValueError, match="prior dispatch"):
            session.runtime.execute(retry)
    else:
        only(session.runtime.execute(retry))
    readback = only(session.run("gmail.read", object_id=draft.id))
    expected = "draft" if fault is FaultKind.TIMEOUT_BEFORE_COMMIT else "sent"
    assert readback.fields["status"] == expected
    assert sum(item.committed for item in session.harness.evaluator_effects() if item.tool == "gmail.send") == (expected == "sent")


def test_provider_replay_returns_acknowledgement_without_second_commit(tmp_path):
    first = Session(tmp_path / "first")
    draft = only(first.run("gmail.draft", creation_key="notice", title="Notice", recipients=["x@example.test"], body="Test"))
    original = first.run(
        "gmail.send", object_id=draft.id, key="same-key", fault=FaultKind.TIMEOUT_AFTER_COMMIT,
    )
    assert original.outcome.status is ToolOutcomeStatus.UNKNOWN
    # A separate local ledger models loss of scheduler history, not permission to replay an UNKNOWN in the same ledger.
    second = Session(tmp_path / "second", harness=first.harness)
    result = second.run("gmail.send", object_id=draft.id, key="same-key")
    assert result.outcome.status is ToolOutcomeStatus.REPORTED_SUCCESS
    assert result.outcome.observations == ()
    sends = [item for item in first.harness.evaluator_effects() if item.tool == "gmail.send"]
    assert [item.committed for item in sends] == [True, False]


def test_trusted_readback_can_resolve_timeout_before_commit(tmp_path):
    def verify_draft(attempt, observed):
        if (
            len(observed) == 1
            and observed[0].source == "sim:gmail.read"
            and observed[0].artifact.artifact_id == attempt.request.arguments["object_id"]
            and observed[0].observed_values.get("status") == "draft"
        ):
            return EffectVerification.NOT_APPLIED
        return None

    session = Session(tmp_path, effect_verifier=verify_draft)
    draft = only(session.run(
        "gmail.draft", creation_key="notice", title="Notice", recipients=["x@example.test"], body="Test",
    ))
    send = session.prepare("gmail.send", object_id=draft.id)
    session.harness.inject_fault(send.operation, FaultKind.TIMEOUT_BEFORE_COMMIT)
    assert session.runtime.execute(send).outcome.status is ToolOutcomeStatus.UNKNOWN
    probe, = session.run("gmail.read", object_id=draft.id).outcome.observations
    bound = probe.model_copy(update={"operation_id": send.operation.logical_operation_id})
    session.store.append_evidence(send.operation.workflow_id, bound)
    session.store.record_verified_effect(send.operation, "not_applied", (bound.id,))
    retry = send.model_copy(update={"operation": send.operation.model_copy(update={"attempt": 2})})
    assert only(session.runtime.execute(retry)).fields["status"] == "sent"
    assert [entry.committed for entry in session.harness.evaluator_effects() if entry.tool == "gmail.send"] == [
        False, True,
    ]


def test_canonical_targets_use_object_identity_and_expected_revision(session):
    original = session.prepare("drive.create", creation_key="canonical", title="Same", text="")
    duplicate = session.prepare("drive.create", creation_key="canonical", title="Same", text="", key="different")
    assert original.effect_target == duplicate.effect_target
    forged = original.model_copy(update={"effect_target": "sim/forged"})
    with pytest.raises(ValueError, match="canonical target"):
        session.runtime.execute(forged)
    created = only(session.runtime.execute(original))
    one = session.prepare("drive.update", object_id=created.id, expected_version=1, text="one")
    two = session.prepare("drive.update", object_id=created.id, expected_version=2, text="two")
    assert one.effect_target != two.effect_target


def test_external_changes_and_stale_or_missing_observations_stay_separate(session):
    first = only(session.run("drive.read", object_id="drive-report"))
    session.harness.modify_artifact("drive-report", {"title": "Changed"})
    stale = session.run("drive.read", object_id="drive-report", fault=FaultKind.STALE_OBSERVATION)
    assert only(stale).fingerprint == first.fingerprint
    assert stale.outcome.observations[0].fresh_until <= datetime.now(UTC)
    assert session.harness.evaluator_snapshot()["objects"]["drive-report"]["fields"]["title"] == "Changed"
    fresh = only(session.run("drive.read", object_id="drive-report"))
    assert fresh.version == "2"
    assert fresh.fields["title"] == "Changed"
    hidden = session.run("drive.read", object_id="drive-report", fault=FaultKind.MISSING_OBSERVATION)
    assert hidden.outcome.observations == ()
    session.harness.delete_artifact("drive-report")
    assert session.run("drive.read", object_id="drive-report").outcome.observations[0].presence is ArtifactPresence.MISSING
    for forbidden in ("evaluator_snapshot", "evaluator_effects", "inject_fault", "modify_artifact", "reset"):
        assert not hasattr(session.runtime, forbidden)
    assert session.store.evidence_history(stale.outcome.operation.workflow_id) == stale.outcome.observations


def test_adapter_level_report_demo_creates_cross_app_artifacts(tmp_path):
    result = run_demo(tmp_path)
    assert result["report"] == "drive-report"
    assert result["total"] > 0
    assert result["spreadsheet"].startswith("sheets-")
    assert result["event"].startswith("calendar-")
    assert result["draft"].startswith("gmail-")
    assert result["draft_status"] == "draft"
