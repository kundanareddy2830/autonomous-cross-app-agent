"""Offline tests of staged approval, durable recovery and observed provider effects."""

from contextlib import closing, contextmanager
import json
import socket
import sqlite3
import subprocess
import sys
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import Request, urlopen

import pytest

from backend.product.atomic_local import AtomicLocalWorkspace
from backend.product.horizon_catalog import CATALOG, seed, task, validate
from backend.product.horizon_runtime import HorizonRuntime


def setup(tmp_path, family="onboarding", provider=AtomicLocalWorkspace, *, budget=400):
    world = provider(tmp_path / "provider.sqlite")
    seed(world.path)
    runtime = HorizonRuntime(tmp_path / "runtime.sqlite", world)
    return world, runtime, runtime.preview("Run the " + family, budget=budget)


def edit(world, target, patch):
    with closing(sqlite3.connect(world.path)) as db, db:
        row, = db.execute("SELECT fields FROM objects WHERE target=?", (target,)).fetchone()
        db.execute("UPDATE objects SET fields=?, revision=revision+1 WHERE target=?",
                   (json.dumps(dict(json.loads(row), **patch)), target))


def status(run):
    return {task["id"]: task["status"] for task in run["steps"]}


def finish(runtime, run):
    for _ in range(21):
        if all(state == "verified" for state in status(run).values()):
            return run
        assert run["proposed"], status(run)
        runtime.approve(run["id"], run["proposed"])
        run = runtime.advance(run["id"])
    pytest.fail("Workflow did not finish in the bounded number of stages")


@pytest.mark.parametrize("family,n", (("reporting", 3), ("onboarding", 6), ("inventory", 12), ("coordination", 20)))
def test_catalog_workflow_completes_and_provider_independently_matches(tmp_path, family, n):
    world, runtime, run = setup(tmp_path, family)
    assert run["graph"]["tasks"] == n
    assert len({step["target"] for step in run["steps"]}) == n
    assert run["graph"]["depth"] <= n
    if n > 3:
        assert run["graph"]["roots"] > 1 and run["graph"]["fan_in_nodes"] > 0
    assert len(run["proposed"]) == run["graph"]["roots"]
    assert all(world.read(step["target"]) is None for step in run["steps"])
    final = finish(runtime, run)
    with closing(sqlite3.connect(world.path)) as db:
        actual = {target: (op, json.loads(fields)) for target, op, fields in db.execute(
            "SELECT target,operation,fields FROM objects WHERE operation IS NOT NULL")}
    assert len(actual) == n
    assert all(actual[step["target"]] == (run["id"] + "/" + step["id"], final["approved"][step["target"]])
               for step in final["steps"])
    assert sum(e.get("role") == "mutation" for e in final["events"]) == n


def test_invalid_dependency_graph_is_rejected():
    with pytest.raises(ValueError, match="cycle"):
        validate((task("one", "sheets", "One", field="two.field"),
                  task("two", "sheets", "Two", field="one.field")))
    with pytest.raises(ValueError, match="Unresolved"):
        validate((task("one", "sheets", "One", field="drive:report.unknown"),))
    assert all(validate(tasks) for tasks in CATALOG.values())


def test_derived_mutation_waits_for_exact_separate_approval(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting")
    with pytest.raises(PermissionError):
        runtime.advance(run["id"])
    runtime.approve(run["id"], run["proposed"])
    stage = runtime.advance(run["id"])
    child = next(step for step in stage["steps"] if step["id"] == "variance-review")
    assert stage["proposed"][child["target"]]["revenue"] == 42000
    assert world.read(child["target"]) is None
    with pytest.raises(ValueError, match="Approval"):
        runtime.approve(run["id"], {child["target"]: {"revenue": 0}})
    runtime.advance(run["id"])
    assert world.read(child["target"]) is None


def test_relevant_and_unrelated_fields_preserve_scoped_dependents(tmp_path):
    world, runtime, run = setup(tmp_path)
    done = finish(runtime, run)
    edit(world, "drive:hire", {"note": "unrelated"})
    assert all(s["preserved"] for s in runtime.advance(run["id"])["steps"])
    edit(world, "drive:hire", {"role": "Engineer"})
    result = runtime.advance(run["id"])
    assert status(result) == {"roster": "approval-stale", "orientation": "verified",
                              "access-checklist": "blocked", "manager-brief": "verified",
                              "first-week": "blocked", "welcome": "blocked"}
    assert sum(e.get("role") == "mutation" for e in result["events"]) == len(done["steps"])


@pytest.mark.parametrize("fault", ["before", "after", "missing", "conflicting"])
def test_interrupted_sheet_does_not_replay_and_fan_in_waits(tmp_path, fault):
    class FaultySheet(AtomicLocalWorkspace):
        def create(self, target, operation, fields):
            if target.endswith("/roster") and fault == "before":
                raise TimeoutError
            super().create(target, operation, fields)
            if target.endswith("/roster") and fault == "after":
                raise TimeoutError

    world, runtime, run = setup(tmp_path, provider=FaultySheet)
    runtime.approve(run["id"], run["proposed"])
    runtime.advance(run["id"], interrupt=fault in {"missing", "conflicting"})
    if fault in {"missing", "conflicting"}:
        with closing(sqlite3.connect(world.path)) as db, db:
            if fault == "missing":
                db.execute("DELETE FROM app_witnesses")
            else:
                db.execute("UPDATE app_witnesses SET evidence='{}'")
    reopened = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path))
    recovered = reopened.advance(run["id"])
    assert status(recovered)["orientation"] == "verified"
    assert status(recovered)["roster"] == ("verified" if fault == "after" else "uncertain")
    assert status(recovered)["manager-brief"] == ("needs-approval" if fault == "after" else "blocked")
    assert sum(e.get("role") == "mutation" for e in recovered["events"]) == 2
    roster = recovered["steps"][0]
    observed = world.read(roster["target"])
    if fault == "before":
        assert observed is None
    else:
        assert observed is not None and observed.fields == recovered["approved"][roster["target"]]
        assert observed.operation == (run["id"] + "/roster" if fault == "after" else None)


def test_source_outage_before_intent_permits_later_dispatch(tmp_path):
    class Outage(AtomicLocalWorkspace):
        unavailable = False

        def read(self, target):
            if self.unavailable and target == "drive:report":
                raise ConnectionError
            return super().read(target)

    world, runtime, run = setup(tmp_path, "reporting", Outage)
    runtime.approve(run["id"], run["proposed"])
    world.unavailable = True
    stalled = runtime.advance(run["id"])
    assert status(stalled)["actuals"] == "source-unverified"
    assert all(e.get("role") != "mutation" for e in stalled["events"])
    world.unavailable = False
    assert status(runtime.advance(run["id"]))["actuals"] == "verified"


def test_changed_new_payload_requires_reapproval(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting")
    original = run["proposed"]
    runtime.approve(run["id"], original)
    edit(world, "drive:report", {"revenue": 42001})
    changed = runtime.advance(run["id"])
    target = changed["steps"][0]["target"]
    assert world.read(target) is None and changed["proposed"][target]["revenue"] == 42001
    with pytest.raises(ValueError, match="Approval"):
        runtime.approve(run["id"], original)


def test_dispatched_operation_is_never_reapproved_for_changed_input(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting")
    original = run["proposed"]
    runtime.approve(run["id"], original)
    first = runtime.advance(run["id"])
    target = first["steps"][0]["target"]
    assert status(first)["actuals"] == "verified"
    edit(world, "drive:report", {"revenue": 43000})
    reopened = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path))
    changed = reopened.advance(run["id"])
    assert status(changed)["actuals"] == "approval-stale"
    assert status(changed)["variance-review"] == "blocked"
    assert target not in changed["proposed"]
    with pytest.raises(ValueError, match="Approval"):
        reopened.approve(run["id"], {target: dict(original[target], revenue=43000)})
    assert world.read(target).fields == original[target]
    with reopened._db() as db:
        intent, = db.execute("SELECT operation,payload FROM horizon_intents WHERE target=?", (target,)).fetchall()
    assert intent[0] == run["id"] + "/actuals" and json.loads(intent[1]) == original[target]
    assert sum(e.get("role") == "mutation" for e in changed["events"]) == 1


def test_stale_saved_proposal_after_restart_cannot_dispatch_or_revive_old_approval(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting")
    old = run["proposed"]
    target = run["steps"][0]["target"]
    edit(world, "drive:report", {"revenue": 42001})
    reopened = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path))
    # Approval binds the historical display. Dispatch must still revalidate it.
    reopened.approve(run["id"], old)
    stale = reopened.advance(run["id"])
    assert stale["proposed"][target]["revenue"] == 42001 and world.read(target) is None
    assert target not in stale["approved"]
    assert any(event["event"] == "stage-approval-invalidated" and event["writes"] == old for event in stale["events"])
    edit(world, "drive:report", {"revenue": 42000})
    reverted = reopened.advance(run["id"])
    assert reverted["proposed"] == old and world.read(target) is None
    edit(world, "drive:report", {"revenue": 42001})
    fresh = reopened.advance(run["id"])
    reopened.approve(run["id"], fresh["proposed"])
    result = reopened.advance(run["id"])
    assert status(result)["actuals"] == "verified"
    assert world.read(target).fields["revenue"] == 42001
    assert sum(e.get("role") == "mutation" for e in result["events"]) == 1


def test_failed_intent_transaction_rolls_back_snapshot_debit_and_provider_call(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting")
    runtime.approve(run["id"], run["proposed"])
    target = run["steps"][0]["target"]
    before = runtime.get(run["id"])
    with runtime._db() as db:
        db.execute("""CREATE TRIGGER fail_mutation_charge BEFORE INSERT ON events
                      WHEN json_extract(NEW.detail, '$.role') = 'mutation'
                      BEGIN SELECT RAISE(ABORT, 'injected write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="injected write failure"):
        runtime.advance(run["id"])
    stalled = runtime.get(run["id"])
    assert stalled["remaining"] == before["remaining"] - 1  # The source recheck did succeed.
    assert not stalled["steps"][0].get("dispatched") and world.read(target) is None
    assert not any(e.get("role") == "mutation" for e in stalled["events"])
    with runtime._db() as db:
        assert db.execute("SELECT count(*) FROM horizon_intents").fetchone() == (0,)
        db.execute("DROP TRIGGER fail_mutation_charge")
    resumed = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path)).advance(run["id"])
    assert status(resumed)["actuals"] == "verified"
    assert sum(e.get("role") == "mutation" for e in resumed["events"]) == 1


def test_intent_snapshot_disagreement_fails_closed(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting")
    runtime.approve(run["id"], run["proposed"])
    runtime.advance(run["id"], interrupt=True)
    target = run["steps"][0]["target"]
    with runtime._db() as db:
        db.execute("UPDATE horizon_intents SET payload='{}' WHERE target=?", (target,))
    reopened = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path))
    with pytest.raises(PermissionError, match="durable intents disagree"):
        reopened.advance(run["id"])
    assert world.read(target).fields == run["proposed"][target]
    assert sum(e.get("role") == "mutation" for e in reopened.get(run["id"])["events"]) == 1


def test_two_interruptions_leave_ambiguous_fan_in_and_verified_independent_effect(tmp_path):
    world, runtime, run = setup(tmp_path)
    runtime.approve(run["id"], run["proposed"])
    runtime.advance(run["id"], interrupt=True)  # Roster committed without an acknowledgment.
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute("DELETE FROM app_witnesses")
    restarted = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path))
    restarted.advance(run["id"], interrupt=True)  # Orientation can dispatch independently.
    again = HorizonRuntime(runtime.path, AtomicLocalWorkspace(world.path))
    final = again.advance(run["id"])
    assert status(final)["orientation"] == "verified" and final["steps"][1]["recovered"]
    assert status(final)["roster"] == "uncertain" and status(final)["manager-brief"] == "blocked"
    assert world.read(final["steps"][0]["target"]).operation is None
    assert world.read(final["steps"][1]["target"]).operation == run["id"] + "/orientation"
    manager = next(s for s in final["steps"] if s["id"] == "manager-brief")
    assert world.read(manager["target"]) is None and manager["target"] not in final["proposed"]
    with again._db() as db:
        assert db.execute("SELECT count(*) FROM horizon_intents").fetchone() == (2,)
    assert sum(e.get("role") == "mutation" for e in final["events"]) == 2


def test_no_mutation_when_budget_cannot_reserve_verification(tmp_path):
    world, runtime, run = setup(tmp_path, "reporting", budget=3)
    runtime.approve(run["id"], run["proposed"])
    result = runtime.advance(run["id"])
    assert status(result)["actuals"] == "budget-blocked"
    assert all(world.read(step["target"]) is None for step in result["steps"])
    assert result["remaining"] >= 0


def test_process_restart_twice_through_http(tmp_path):
    @contextmanager
    def app():
        with socket.socket() as endpoint:
            endpoint.bind(("127.0.0.1", 0))
            port = endpoint.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"

        def call(path, payload=None):
            request = Request(origin + path, data=json.dumps(payload).encode() if payload is not None else None,
                              headers={"Origin": origin, "Content-Type": "application/json"})
            with urlopen(request, timeout=4) as response:
                return json.load(response)

        proc = subprocess.Popen([sys.executable, "-m", "backend.product.server", "--long-horizon",
                                 "--data", str(tmp_path), "--port", str(port)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = monotonic() + 10
            while True:
                try:
                    assert call("/api/capabilities")["execution"] == "horizon"
                    break
                except (URLError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                    if proc.poll() is not None or monotonic() > deadline:
                        raise
                    sleep(.05)
            yield call
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    with app() as call:
        run = call("/api/preview", {"goal": "Prepare the reporting workflow"})
        assert run["graph"]["tasks"] == 3 and "target" not in run["steps"][0]
        call("/api/approve", {"id": run["id"], "writes": run["proposed"]})
        assert call("/api/advance", {"id": run["id"], "interrupt": True})["steps"][0]["status"] == "uncertain"
    with app() as call:
        stage = call("/api/advance", {"id": run["id"]})
        assert stage["steps"][0]["recovered"]
        call("/api/approve", {"id": run["id"], "writes": stage["proposed"]})
        assert call("/api/advance", {"id": run["id"], "interrupt": True})["steps"][1]["status"] == "uncertain"
    with app() as call:
        stage = call("/api/advance", {"id": run["id"]})
        assert stage["steps"][1]["recovered"]
        call("/api/approve", {"id": run["id"], "writes": stage["proposed"]})
        final = call("/api/advance", {"id": run["id"]})
        assert all(step["status"] == "verified" for step in final["steps"])
        assert sum(e.get("role") == "mutation" for e in final["events"]) == 3
