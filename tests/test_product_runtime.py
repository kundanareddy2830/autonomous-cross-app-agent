"""Product recovery regressions using only owned, temporary simulation state."""

from contextlib import closing
import json
import sqlite3

import pytest

from backend.product.atomic_local import AtomicLocalWorkspace
from backend.product.local import LocalWorkspace
from backend.product.runtime import Runtime

GOAL = "Summarize the quarterly report in Sheets, schedule a Calendar event and prepare a draft."


def prepare(tmp_path):
    world = LocalWorkspace(tmp_path / "provider.sqlite")
    runtime = Runtime(tmp_path / "execution.sqlite", world)
    preview = runtime.preview(GOAL)
    return world, runtime, preview


def test_restart_reconciles_exact_write_and_finishes_without_duplicate(tmp_path):
    world, runtime, run = prepare(tmp_path)
    runtime.approve(run["id"], run["proposed"])
    paused = runtime.advance(run["id"], interrupt=True)
    first = paused["steps"][0]
    assert first["status"] == "uncertain"
    assert world.read(first["target"]) is not None

    reopened = Runtime(runtime.path, LocalWorkspace(world.path))
    resolved = reopened.advance(run["id"])
    assert all(step["status"] == "verified" for step in resolved["steps"])
    mutations = [event["target"] for event in resolved["events"] if event.get("role") == "mutation"]
    assert mutations == [step["target"] for step in resolved["steps"]]


def test_changed_relevant_field_preserves_independent_calendar_work(tmp_path):
    world, runtime, run = prepare(tmp_path)
    runtime.approve(run["id"], run["proposed"])
    runtime.advance(run["id"])
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute("UPDATE objects SET revision=2, fields=? WHERE target='drive:quarterly'",
                   (json.dumps({"revenue": 130000, "period": "Q4", "note": "Updated"}),))
    result = runtime.advance(run["id"])
    assert [step["status"] for step in result["steps"]] == ["approval-stale", "verified", "blocked"]
    assert sum(event.get("role") == "mutation" for event in result["events"]) == 3


def test_missing_effect_stays_unresolved_and_independent_task_continues(tmp_path):
    world, runtime, run = prepare(tmp_path)
    runtime.approve(run["id"], run["proposed"])
    paused = runtime.advance(run["id"], interrupt=True)
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute("DELETE FROM objects WHERE target=?", (paused["steps"][0]["target"],))
    result = runtime.advance(run["id"])
    assert [step["status"] for step in result["steps"]] == ["uncertain", "verified", "blocked"]
    assert sum(event.get("role") == "mutation" for event in result["events"]) == 2


def test_exact_approval_correlates_to_preview(tmp_path):
    _, runtime, run = prepare(tmp_path)
    with pytest.raises(ValueError, match="approve"):
        runtime.advance(run["id"])
    with pytest.raises(ValueError, match="match"):
        runtime.approve(run["id"], {})
    with pytest.raises(ValueError, match="catalog"):
        runtime.preview("Send the quarterly report")


def test_http_application_reopens_same_run_after_process_restart(tmp_path):
    from contextlib import contextmanager
    import socket
    import subprocess
    import sys
    from time import monotonic, sleep
    from urllib.error import URLError
    from urllib.request import ProxyHandler, Request, build_opener

    with socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        port = endpoint.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    urlopen = build_opener(ProxyHandler({})).open

    @contextmanager
    def application():
        with subprocess.Popen(
            [sys.executable, "-m", "backend.product.server", "--data", str(tmp_path), "--port", str(port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ) as process:
            try:
                deadline = monotonic() + 10
                while monotonic() < deadline:
                    try:
                        with urlopen(origin, timeout=1) as response:
                            assert b"Workspace Agent" in response.read()
                        break
                    except (URLError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                        if process.poll() is not None:
                            raise
                        sleep(.05)
                else:
                    pytest.fail("Local application did not start")
                yield
            finally:
                process.terminate()
                process.wait(timeout=5)

    def post(path, body):
        request = Request(origin + path, data=json.dumps(body).encode(),
                          headers={"Origin": origin, "Content-Type": "application/json"})
        with urlopen(request, timeout=3) as response:
            return json.load(response)

    with application():
        run = post("/api/preview", {"goal": GOAL})
        post("/api/approve", {"id": run["id"], "writes": run["proposed"]})
        result = post("/api/advance", {"id": run["id"], "interrupt": True})
        assert result["steps"][0]["status"] == "uncertain"
        with closing(sqlite3.connect(tmp_path / "provider.sqlite")) as db:
            target, = db.execute("SELECT target FROM app_witnesses").fetchone()
            assert target in result["proposed"] and target.startswith("sheets:")
            assert "target" not in result["steps"][0]
    with application():
        result = post("/api/advance", {"id": run["id"]})
    assert [step["status"] for step in result["steps"]] == ["verified"] * 3
    assert sum(event.get("role") == "mutation" for event in result["events"]) == 3


def test_runtime_does_not_resume_ambiguous_sheet_without_atomic_witness(tmp_path):
    world = AtomicLocalWorkspace(tmp_path / "provider.sqlite")
    runtime = Runtime(tmp_path / "execution.sqlite", world)
    run = runtime.preview(GOAL)
    runtime.approve(run["id"], run["proposed"])
    runtime.advance(run["id"], interrupt=True)
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute("DELETE FROM app_witnesses")
    resumed = Runtime(runtime.path, AtomicLocalWorkspace(world.path)).advance(run["id"])
    assert [step["status"] for step in resumed["steps"]] == ["uncertain", "verified", "blocked"]
    assert sum(event.get("role") == "mutation" for event in resumed["events"]) == 2
