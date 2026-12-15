"""Mock Google HTTP through the actual local product server and durable runtime."""

from dataclasses import replace
from hashlib import sha256
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

import pytest

from backend.product.google_live import GoogleProvider, GoogleTarget
from backend.product.google_runtime import GoogleRuntime
from backend.product import server

GOAL = "Summarize the quarterly report in a spreadsheet and schedule a Calendar event."
CONFIG = GoogleTarget(subject="sandbox", email="sandbox@example.test", project_id="test-project",
                      report_id="report", spreadsheet_id="book", sheet_id=0, sheet_title="Test",
                      row=2, calendar_id="example@group.calendar.google.com", event_id="a" * 32,
                      start="2030-12-15T10:00:00+05:30", end="2030-12-15T10:15:00+05:30",
                      exclusive_writer=True)


class Workspace:
    def __init__(self):
        self.source = {"period": "Q4", "revenue": 42, "note": "sample"}
        self.cells = []
        self.event = None
        self.posts = []
        self.lost = None
        self.expired = False

    def send(self, request, timeout):
        url = urlsplit(request.full_url)
        path = unquote(url.path)
        method = request.get_method()
        if self.expired:
            raise HTTPError(request.full_url, 401, "expired", {}, None)
        if method == "POST":
            self.posts.append((url.netloc, path))
            body = json.loads(request.data)
            if path.endswith(":batchUpdate"):
                change = body["requests"][0]["updateCells"]
                assert change["start"] == {"sheetId": 0, "rowIndex": 1, "columnIndex": 0}
                self.cells = [next(iter(x["userEnteredValue"].values())) for x in change["rows"][0]["values"]]
                if self.lost == "sheet":
                    raise TimeoutError
            else:
                assert url.query == "sendUpdates=none" and "attendees" not in body
                self.event = dict(body, status="confirmed")
                if self.lost == "calendar":
                    raise TimeoutError
            return b"{}"
        if path == "/v1/userinfo":
            value = {"sub": CONFIG.subject, "email": CONFIG.email, "email_verified": True}
        elif path.startswith("/drive"):
            value = self.source if url.query == "alt=media" else {
                "id": path.rsplit("/", 1)[-1], "ownedByMe": True, "trashed": False}
        elif "/values/" in path:
            value = {"values": [self.cells]} if self.cells else {}
        elif path == "/v4/spreadsheets/book":
            value = {"sheets": [{"properties": {"sheetId": 0, "title": "Test"}}]}
        elif path.endswith("/events"):
            value = {"accessRole": "owner"}
        elif self.event is not None:
            value = self.event
        else:
            raise HTTPError(request.full_url, 404, "not found", {}, None)
        return json.dumps(value).encode()

    def provider(self, key=b"x" * 32, config=CONFIG):
        provider = GoogleProvider(config, key, sender=self.send)
        provider.accept_token("mock-token")
        return provider


def prepare(tmp_path, world, goal=GOAL):
    runtime = GoogleRuntime(tmp_path / "google.sqlite", world.provider())
    run = runtime.preview(goal)
    runtime.approve(run["id"], run["proposed"])
    return runtime, run["id"]


def states(run):
    return [step["status"] for step in run["steps"]]


def test_google_denial_keeps_only_allowlisted_categories():
    from io import BytesIO
    from backend.product.google_live import GoogleAccessDenied

    response = {"error": {"status": "PERMISSION_DENIED", "message": "private-account",
                          "details": [{"reason": "SERVICE_DISABLED", "metadata": {"consumer": "private-project"}},
                                      {"reason": "private-provider-string"}]}}
    error = HTTPError("https://gmail.googleapis.com/gmail/v1/users/me/profile", 403, "Denied", {},
                      BytesIO(json.dumps(response).encode()))
    denied = GoogleAccessDenied(error)
    assert denied.status == 403 and denied.reasons == ["PERMISSION_DENIED", "SERVICE_DISABLED"]
    assert "private" not in str(denied)


def test_gmail_read_failure_preserves_http_status_without_provider_payload():
    from io import BytesIO
    from backend.product.google_live import GoogleReadFailure

    def reject(request, timeout):
        assert request.method == "GET"
        raise HTTPError(request.full_url, 400, "private provider message", {}, BytesIO(b"private payload"))

    google = GoogleProvider(CONFIG, b"x" * 32, sender=reject, enable_gmail=True)
    google._token = "test-token"
    with pytest.raises(GoogleReadFailure) as error:
        google._request("/gmail/v1/users/me/messages?q=fixture")
    assert error.value.status == 400 and "private" not in str(error.value)


def test_selected_sheet_recovers_lost_ack_without_replay(tmp_path):
    from backend.llm.planning_model import MockPlannerModel
    from backend.product.dynamic import DynamicRuntime
    from backend.product.local_artifacts import LocalArtifacts

    world = Workspace()
    cells = []
    writes = []

    def send(request, timeout):
        path = unquote(urlsplit(request.full_url).path)
        if path == "/drive/v3/files/chosen":
            return b'{"id":"chosen","mimeType":"application/vnd.google-apps.spreadsheet","ownedByMe":true,"trashed":false}'
        if path == "/v4/spreadsheets/chosen":
            return b'{"sheets":[{"properties":{"sheetId":4,"title":"Selected"}}]}'
        if path.endswith("/values/'Selected'!A20:C20"):
            return json.dumps({"values": [cells]} if cells else {}).encode()
        if path == "/v4/spreadsheets/chosen:batchUpdate":
            update = json.loads(request.data)["requests"][0]["updateCells"]
            assert update["start"] == {"sheetId": 4, "rowIndex": 19, "columnIndex": 0}
            cells.extend(next(iter(x["userEnteredValue"].values())) for x in update["rows"][0]["values"])
            writes.append(path)
            raise TimeoutError
        return world.send(request, timeout)

    (tmp_path / "inputs").mkdir()
    google = GoogleProvider(CONFIG, b"x" * 32, sender=send)
    google.accept_token("mock-token")
    artifacts = LocalArtifacts(tmp_path, (), google=google, google_writes=True)
    artifacts.upload("values.json", b'{"label":"December","value":96}')
    artifacts.attach("google-selected-row", {"kind": "sheet-target", "id": "chosen",
                     "range": "Selected!A20:C20", "exclusive_writer": True})
    proposal = {"tasks": [{"id": "record", "tool": "write-selected-sheet", "title": "Record",
                 "inputs": ["input:google-selected-row.destination", "input:values.json.label",
                            "input:values.json.value"]}], "unsupported": []}
    model = MockPlannerModel((json.dumps(proposal),))
    runtime = DynamicRuntime(tmp_path, artifacts, model)
    record = runtime.preview("Record December revenue in my selected row")
    preview = runtime.public_details(record)
    assert next(iter(preview["external_actions"].values()))["range"] == "Selected!A20:C20"
    runtime.approve_digest(record["id"], preview["approval_digest"], authorize_google=True)
    assert states(runtime.advance(record["id"])) == ["uncertain"]
    reopened = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, (), google=google, google_writes=True), model)
    assert states(reopened.advance(record["id"])) == ["verified"]
    assert len(writes) == 1 and cells[:2] == ["December", 96]


@pytest.mark.parametrize("tool,args", [
    ("upload-drive-text", ("Review.txt", "Verified figures")),
    ("create-calendar-event", ("Review", "2030-12-16T10:00:00+05:30", "2030-12-16T10:15:00+05:30")),
])
def test_new_google_creates_require_matching_readback(tmp_path, tool, args):
    from backend.product.connected_effects import ConnectedEffects

    world = Workspace()
    posts = []
    event = {}

    def send(request, timeout):
        url = urlsplit(request.full_url)
        if url.path == "/upload/drive/v3/files":
            posts.append(url.path)
            assert b"Verified figures" in request.data
            assert request.headers["Content-type"].startswith("multipart/related; boundary=")
            return b'{"id":"new-file"}'
        if url.path == "/drive/v3/files/new-file":
            return (b"Verified figures" if url.query == "alt=media" else
                    b'{"id":"new-file","name":"Review.txt","mimeType":"text/plain","trashed":false}')
        if url.query.startswith("timeMin="):
            return b'{"items":[]}'
        if request.method == "POST" and url.path.endswith("/events"):
            posts.append(url.path)
            event.update(json.loads(request.data), status="confirmed")
            assert url.query == "sendUpdates=none"
            return json.dumps({"id": event["id"]}).encode()
        if event and url.path.endswith("/" + event["id"]):
            return json.dumps(event).encode()
        return world.send(request, timeout)

    google = GoogleProvider(CONFIG, b"x" * 32, sender=send)
    google.accept_token("mock-token")
    adapter = ConnectedEffects(tmp_path / "effects.sqlite", google)
    recipe = {"label": "test", **{f"input_{i}": value for i, value in enumerate(args, 1)}}
    target = f"{tool}:run/task"
    adapter.create(target, "run/task", recipe)
    assert adapter.read(target)[1] == "run/task" and len(posts) == 1
    if event:
        event["summary"] = "Changed"
        assert adapter.read(target) is None


@pytest.mark.parametrize("lost_ack", [False, True])
def test_selected_google_data_and_consented_synthesis_create_verified_draft(tmp_path, lost_ack):
    from backend.llm.planning_model import MockPlannerModel, ModelReply
    from backend.product.dynamic import DynamicRuntime
    from backend.product.local_artifacts import LocalArtifacts

    world = Workspace()
    drafts = []

    def send(request, timeout):
        path = unquote(urlsplit(request.full_url).path)
        if "/values/" in path and "'Finance'!A1:B3" in path:
            return b'{"values":[["region","revenue"],["North",41],["South",39]]}'
        if path == "/gmail/v1/users/me/drafts" and request.method == "POST":
            drafts.append(json.loads(request.data)["message"]["raw"])
            if lost_ack:
                raise TimeoutError
            return b'{"id":"draft-1"}'
        if path == "/gmail/v1/users/me/drafts/draft-1":
            return json.dumps({"id": "draft-1", "message": {"raw": drafts[-1]}}).encode()
        return world.send(request, timeout)

    class Analysis:
        name = "fixture"
        disclosure_destination = "https://fixture.invalid/analysis"
        calls = []

        def generate(self, prompt, *, timeout):
            self.calls.append(json.loads(prompt.user))
            return ModelReply(json.dumps({"markdown": "## Finding\nRevenue was 80 across both regions [source 2]."}))

    (tmp_path / "inputs").mkdir()
    google = GoogleProvider(CONFIG, b"x" * 32, sender=send, enable_gmail=True)
    google.accept_token("mock-token")
    analysis = Analysis()
    artifacts = LocalArtifacts(tmp_path, (), google=google, google_writes=True, synthesis=analysis)
    artifacts.upload("brief.txt", b"Check regional revenue.")
    artifacts.upload("draft.json", b'{"recipient":"test@example.com","subject":"Review"}')
    artifacts.attach("google-selected-finance", {"kind": "sheets", "id": "chosen", "range": "Finance!A1:B3"})
    proposed = [
        {"id": "analysis", "tool": "ai-synthesize", "title": "Analyze", "inputs":
         ["input:brief.txt.text", "input:google-selected-finance.text"]},
        {"id": "report", "tool": "write-docx", "title": "Report", "inputs": ["task:analysis.result"]},
        {"id": "draft", "tool": "create-gmail-draft", "title": "Draft", "inputs":
         ["input:draft.json.recipient", "input:draft.json.subject", "task:analysis.result"]},
    ]
    if lost_ack:
        proposed[-1].update(inputs=["task:analysis.result"], arguments={"recipient": "test@example.com", "subject": "Review"})
    planner = MockPlannerModel((json.dumps({"tasks": proposed, "unsupported": []}),))
    run = DynamicRuntime(tmp_path, artifacts, planner)
    record = run.preview("Analyze both regions and prepare a draft", selected=["brief.txt", "draft.json"])
    run_id = record["id"]
    details = run.public_details(record)
    assert details["content_disclosures"][0]["destination"] == Analysis.disclosure_destination
    assert not analysis.calls
    with pytest.raises(PermissionError):
        run.approve_digest(run_id, details["approval_digest"])
    run.approve_digest(run_id, details["approval_digest"], authorize_content=True)
    run.set_paused(run_id, True)
    with pytest.raises(PermissionError):
        run.advance(run_id)
    assert not analysis.calls
    run.set_paused(run_id, False)
    record = run.advance(run_id)
    assert len(analysis.calls) == 1 and "North,41" in analysis.calls[0]["sources"]["source 2"]
    details = run.public_details(record)
    assert len(details["external_actions"]) == 1 and not drafts
    action, = details["external_actions"].values()
    assert action["payload"]["to"] == "test@example.com" and action["payload"]["subject"] == "Review"
    run.approve_digest(run_id, details["approval_digest"], authorize_google=True)
    record = run.advance(run_id)
    assert states(record) == ["verified", "verified", "uncertain" if lost_ack else "verified"]
    reopened = LocalArtifacts(tmp_path, (), google=google, google_writes=True, synthesis=analysis)
    record = DynamicRuntime(tmp_path, reopened, planner).advance(run_id)
    assert states(record)[-1] == ("uncertain" if lost_ack else "verified")
    assert len(drafts) == len(analysis.calls) == 1 and len(reopened.allowed) == 2
    assert not world.posts


@pytest.mark.parametrize("lost", ["sheet", "calendar"])
def test_office_and_connected_mutations_in_one_dynamic_graph(tmp_path, lost):
    from backend.llm.planning_model import MockPlannerModel
    from backend.product.dynamic import DynamicRuntime
    from backend.product.local_artifacts import LocalArtifacts
    from backend.product.office import write_document

    incoming = tmp_path / "inputs"
    incoming.mkdir()
    (incoming / "brief.docx").write_bytes(write_document(".docx", "Brief", "Check invoices and reconcile totals."))
    (incoming / "sales.xlsx").write_bytes(write_document(".xlsx", "", "region,revenue\nNorth,21\nSouth,21\n"))
    tasks = [
        ("data", "profile-csv", ["input:sales.xlsx.text"]),
        ("report", "write-pdf", ["input:brief.docx.text", "task:data.result"]),
        ("table", "write-xlsx", ["task:data.result"]),
        ("sheet", "write-google-sheet", ["input:google-drive.period", "input:google-drive.revenue"]),
        ("followup", "write-pptx", ["task:report.result", "task:sheet.result"]),
        ("event", "insert-google-event", ["input:google-drive.period"]),
        ("decision", "write-docx", ["task:event.result"]),
    ]
    model = MockPlannerModel((json.dumps({"unsupported": [], "tasks": [
        {"id": task, "tool": tool, "title": task.title(), "inputs": inputs}
        for task, tool, inputs in tasks]}),))
    world = Workspace()
    world.lost = lost

    def reopen():
        return DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ("brief.docx", "sales.xlsx"),
                              google=world.provider(), google_writes=True), model)

    runtime = reopen()
    record = runtime.preview("Profile sales and report findings, record the figures and schedule the review")
    run_id = record["id"]
    with pytest.raises(PermissionError):
        runtime.approve_digest(run_id, runtime.public_details(record)["approval_digest"])
    with pytest.raises(ValueError):
        runtime.approve_digest(run_id, "0" * 64, authorize_google=True)
    assert world.posts == []
    for _ in range(8):
        if record["proposed"]:
            details = runtime.public_details(record)
            runtime.approve_digest(run_id, details["approval_digest"], authorize_google=True)
        runtime = reopen()
        record = runtime.advance(run_id)
        if not record["proposed"] and all(s["status"] in ("verified", "uncertain", "blocked") for s in record["steps"]):
            # A second pass reconciles an acknowledgment lost during this pass.
            record = runtime.advance(run_id)
            if not record["proposed"]:
                break
    assert len(world.posts) == 2
    statuses = {step["id"]: step["status"] for step in record["steps"]}
    assert all(statuses[name] == "verified" for name in ("data", "report", "table", "sheet", "followup"))
    assert statuses["event"] == ("uncertain" if lost == "calendar" else "verified")
    assert statuses["decision"] == ("blocked" if lost == "calendar" else "verified")
    assert runtime.download(run_id, "report")[1].startswith(b"%PDF")
    assert runtime.download(run_id, "table")[0].endswith(".xlsx")
    assert runtime.download(run_id, "followup")[0].endswith(".pptx")
    if lost == "sheet":
        assert runtime.download(run_id, "decision")[0].endswith(".docx")


def test_dynamic_mixed_graph_revalidates_bound_google_fields(tmp_path):
    from backend.llm.planning_model import MockPlannerModel
    from backend.product.dynamic import DynamicRuntime
    from backend.product.local_artifacts import LocalArtifacts

    world = Workspace()
    incoming = tmp_path / "inputs"
    incoming.mkdir()
    (incoming / "note.md").write_text("Check invoices")
    proposal = {"tasks": [
        {"id": "data", "tool": "read-google-drive", "title": "Figures",
         "inputs": ["input:google-drive.period", "input:google-drive.revenue"]},
        {"id": "brief", "tool": "write-report", "title": "Review",
         "inputs": ["task:data.result", "input:note.md.text"]},
        {"id": "slides", "tool": "write-outline", "title": "Outline", "inputs": ["task:brief.result"]},
        {"id": "check", "tool": "write-checklist", "title": "Check", "inputs": ["input:note.md.text"]},
    ], "unsupported": []}
    model = MockPlannerModel((json.dumps(proposal),))
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ("note.md",), google=world.provider()), model)
    plan = runtime.preview("Use connected revenue and local notes for my review")
    run = plan["id"]
    runtime.approve(run, plan["proposed"])
    stage = runtime.advance(run)
    runtime.approve(run, stage["proposed"])
    world.source["note"] = "unrelated correction"
    stage = runtime.advance(run)
    runtime.approve(run, stage["proposed"])
    assert states(runtime.advance(run)) == ["verified"] * 4
    assert "42" in (tmp_path / "outputs" / run / "brief.md").read_text()
    world.source["revenue"] = 45
    resumed = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ("note.md",), google=world.provider()), model)
    assert states(resumed.advance(run)) == ["approval-stale", "blocked", "blocked", "verified"]
    assert not world.posts
    with pytest.raises(PermissionError, match="profile"):
        LocalArtifacts(tmp_path, ("note.md",), google=world.provider(key=b"z"*32))


def test_connected_sheet_and_calendar_evidence_and_disconnect(tmp_path):
    from backend.product.local_artifacts import LocalArtifacts

    world = Workspace()
    provider = world.provider()
    (tmp_path / "inputs").mkdir()
    sources = LocalArtifacts(tmp_path, ("note.md",), google=provider)
    assert sources.source("google-sheet") is None
    provider.create(provider.sheet_target, "fixture-operation", {"period": "Q1", "revenue": 18})
    assert sources.source("google-sheet").fields == {"period": "Q1", "revenue": 18}
    world.cells[1] = 19
    assert sources.source("google-sheet") is None
    provider.create(provider.calendar_target, "fixture-event", {"summary": "Review",
                    "start": CONFIG.start, "end": CONFIG.end})
    assert sources.source("google-calendar").fields["summary"] == "Review"
    world.event["id"] = "other-resource"
    assert sources.source("google-calendar") is None
    provider.disconnect()
    assert sources.source("google-drive") is None


@pytest.mark.parametrize("lost", ["sheet", "restart"])
def test_witness_recovers_after_lost_ack_or_restart(tmp_path, lost):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world)
    world.lost = lost
    runtime.advance(run_id, interrupt=lost == "restart")
    assert len(world.posts) == 1
    resumed = GoogleRuntime(runtime.path, world.provider())
    record = resumed.advance(run_id)
    assert states(record) == ["verified", "verified"] and record["steps"][0]["recovered"]
    resumed.advance(run_id)
    assert len(world.posts) == 2


@pytest.mark.parametrize("marker", ["missing", "conflicting"])
def test_missing_or_conflicting_witness_blocks_calendar(tmp_path, marker):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world)
    runtime.advance(run_id, interrupt=True)
    if marker == "missing":
        world.cells.pop()
    else:
        witness = json.loads(world.cells[2])
        witness["operation"] = "foreign"
        world.cells[2] = json.dumps(witness)
    assert states(runtime.advance(run_id)) == ["uncertain", "blocked"]
    assert len(world.posts) == 1


def test_calendar_lost_response_stays_uncertain_without_witness(tmp_path):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world)
    world.lost = "calendar"
    runtime.advance(run_id)
    assert world.event is not None
    assert states(runtime.advance(run_id)) == ["verified", "uncertain"]
    assert len(world.posts) == 2
    world.event = None
    reopened = GoogleRuntime(runtime.path, world.provider())
    assert states(reopened.advance(run_id)) == ["verified", "uncertain"]
    assert len(world.posts) == 2


def test_source_change_preserves_only_independent_scope(tmp_path):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world, GOAL + " Use an independent Calendar event.")
    assert states(runtime.advance(run_id)) == ["verified", "verified"]
    world.source["note"] = "unrelated source edit"
    assert states(runtime.advance(run_id)) == ["verified", "verified"]
    world.source["revenue"] = 43
    assert states(runtime.advance(run_id)) == ["approval-stale", "verified"]
    assert len(world.posts) == 2


def test_relevant_edit_after_interruption_blocks_dependent_release(tmp_path):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world)
    runtime.advance(run_id, interrupt=True)
    world.source["revenue"] += 1
    reopened = GoogleRuntime(runtime.path, world.provider())
    assert states(reopened.advance(run_id)) == ["approval-stale", "blocked"]
    assert len(world.posts) == 1


def test_expired_auth_and_key_change_block_restart_until_reconnected(tmp_path):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world)
    runtime.advance(run_id, interrupt=True)
    world.expired = True
    with pytest.raises(PermissionError, match="expired"):
        runtime.advance(run_id)
    assert not runtime.provider.connected and len(world.posts) == 1
    world.expired = False
    wrong = GoogleRuntime(runtime.path, world.provider(key=b"y" * 32))
    with pytest.raises(PermissionError, match="witness key"):
        wrong.advance(run_id)
    restored = GoogleRuntime(runtime.path, world.provider())
    assert states(restored.advance(run_id)) == ["verified", "verified"]


def test_exact_approval_and_global_claim_prevent_replays(tmp_path):
    world = Workspace()
    runtime, run_id = prepare(tmp_path, world)
    runtime.advance(run_id)
    world.cells = []  # Even if a previously used target is now empty, don't replay it.
    another = runtime.preview(GOAL)
    with pytest.raises(ValueError, match="every displayed"):
        runtime.approve(another["id"], {})
    runtime.approve(another["id"], another["proposed"])
    assert states(runtime.advance(another["id"])) == ["blocked", "blocked"]
    assert len(world.posts) == 2


def test_unqualified_profile_cannot_prepare_writes(tmp_path):
    world = Workspace()
    runtime = GoogleRuntime(tmp_path / "test.sqlite", world.provider(config=replace(CONFIG, exclusive_writer=False)))
    with pytest.raises(PermissionError, match="exclusive"):
        runtime.preview(GOAL)


def test_google_browser_api_flow_uses_mock_workspace(tmp_path, monkeypatch):
    world = Workspace()
    provider = world.provider()
    actual = server.HTTPServer
    bound = actual(("127.0.0.1", 0), server.BaseHTTPRequestHandler)
    port = bound.server_port
    origin = f"http://127.0.0.1:{port}"

    def factory(address, handler):
        bound.RequestHandlerClass = handler
        return bound

    monkeypatch.setattr(server, "HTTPServer", factory)
    thread = Thread(target=server.serve, args=(tmp_path, port), kwargs={"google": provider}, daemon=True)
    thread.start()

    def call(path, payload=None):
        req = Request(origin + path, data=json.dumps(payload).encode() if payload is not None else None,
                      headers={"Content-Type": "application/json", "Origin": origin})
        with urlopen(req, timeout=5) as response:
            return response.read()

    try:
        assert b"Connected apps" in call("/")
        assert json.loads(call("/api/capabilities"))["google_connected"]
        preview = json.loads(call("/api/preview", {"goal": GOAL}))
        assert "account_id" not in preview and "provider_binding" not in preview
        assert not world.posts and preview["steps"][1]["needs"] == ["sheets"]
        call("/api/approve", {"id": preview["id"], "writes": preview["proposed"]})
        with pytest.raises(HTTPError, match="400"):
            call("/api/advance", {"id": preview["id"], "interrupt": True})
        assert not world.posts
        outcome = json.loads(call("/api/advance", {"id": preview["id"]}))
        assert states(outcome) == ["verified", "verified"]
        assert all("target" not in e and "operation" not in e and "writes" not in e and "payload" not in e
                   for e in outcome["events"])
        assert world.posts[0][0] == "sheets.googleapis.com"
        assert not json.loads(call("/api/google/disconnect", {}))["google_connected"]
    finally:
        bound.shutdown()
        thread.join(timeout=5)


def test_public_run_projects_only_approval_and_task_summary():
    target = "sheets:exact-workbook:0:2"
    payload = {"period": "Q4", "revenue": 42}
    view = server.public_run({
        "id": "run", "mode": "google", "remaining": 3, "planner": "offline-catalog",
        "approved": {target: payload}, "proposed": {target: payload, "unexpected": {"oauth_token": "private"}},
        "account_id": "private", "provider_binding": "private", "goal": "unnecessary private goal",
        "steps": [{"target": target, "app": "sheets", "fields": ["period", "revenue"],
                   "needs": [], "status": "verified", "marker": "private", "operation": "private"}],
        "events": [{"event": "verified", "target": target, "operation": "private", "reason": "private",
                    "source_revisions": {"private": 1}}, {"event": "private-provider-event", "raw": "private"}],
    })
    assert view["approved"] is True and view["proposed"] == {target: payload}
    assert view["events"] == [{"event": "verified", "task": "sheets"}]
    assert "private" not in json.dumps(view)


def test_mock_demo_interruption_through_http_and_process_restart(tmp_path):
    from contextlib import contextmanager
    import socket
    import subprocess
    import sys
    from time import monotonic, sleep
    from urllib.error import URLError

    with socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        port = endpoint.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"

    def call(path, payload=None):
        prefix = Request(origin + path, data=json.dumps(payload).encode() if payload is not None else None,
                         headers={"Origin": origin, "Content-Type": "application/json"})
        with urlopen(prefix, timeout=3) as response:
            return json.load(response)

    @contextmanager
    def app():
        with subprocess.Popen([sys.executable, "-m", "experiments.google_product_mock_demo",
                               "--data", str(tmp_path), "--port", str(port)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                deadline = monotonic() + 10
                while monotonic() < deadline:
                    try:
                        assert call("/api/capabilities")["mock_demo"]
                        break
                    except (URLError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                        if process.poll() is not None:
                            raise
                        sleep(0.05)
                else:
                    pytest.fail("Mock Google application did not start")
                yield
            finally:
                process.terminate()
                process.wait(timeout=5)

    with app():
        preview = call("/api/preview", {"goal": GOAL})
        run_id = preview["id"]
        call("/api/approve", {"id": run_id, "writes": preview["proposed"]})
        first = call("/api/advance", {"id": run_id, "interrupt": True})
        assert first["steps"][0]["status"] == "uncertain"
    with app():
        assert call("/api/run/" + run_id)["steps"][0]["status"] == "uncertain"
        recovered = call("/api/advance", {"id": run_id})
        assert recovered["steps"][0]["recovered"] and states(recovered) == ["verified", "verified"]
        assert json.loads((tmp_path / "mock-provider.json").read_bytes())["posts"] == ["sheets", "calendar"]
