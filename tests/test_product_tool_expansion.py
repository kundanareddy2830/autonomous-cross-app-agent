import base64
from email.message import EmailMessage
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.product.dynamic import DynamicRuntime
from backend.product.local_artifacts import LocalArtifacts
from backend.product.operator_tools import BrowserTool, NotepadTool, matches_submission
from backend.product.research_web import WebResearch, fetch
from backend.product import research_web, workspace_creates, workspace_reads


def test_gmail_search_keeps_empty_result_metadata_and_projects_only_ids():
    from urllib.parse import parse_qs, urlsplit

    replies = iter(({"resultSizeEstimate": 0}, {"resultSizeEstimate": 1, "messages": [
        {"id": "message-1", "threadId": "thread-1", "snippet": "never exposed"}], "nextPageToken": "private"}))

    def request(path):
        parsed = urlsplit(path)
        assert parsed.path == "/gmail/v1/users/me/messages"
        assert parse_qs(parsed.query) == {"q": ["subject:fixture"], "maxResults": ["25"]}
        return next(replies)

    google = SimpleNamespace(enable_gmail=True, _request=request)
    assert workspace_reads.search_mail(google, "subject:fixture") == {"messages": [], "more": False}
    assert workspace_reads.search_mail(google, "subject:fixture") == {
        "messages": [{"id": "message-1", "threadId": "thread-1"}], "more": True}


def test_web_result_enters_durable_graph_only_after_explicit_approval(tmp_path):
    (tmp_path / "inputs").mkdir()
    requests = []

    def read(url, headers):
        requests.append(url)
        return "text/html", b"<p>Public evidence</p><script>hidden()</script>"

    artifacts = LocalArtifacts(tmp_path, (), web=WebResearch(reader=read))
    artifacts.upload("source.txt", b"https://example.com/report")
    plan = {"tasks": [
        {"id": "read", "title": "Read public report", "tool": "extract-website", "inputs": ["input:source.txt.text"]},
        {"id": "note", "title": "Save evidence", "tool": "write-txt", "inputs": ["task:read.result"]}],
        "unsupported": []}
    runtime = DynamicRuntime(tmp_path, artifacts, MockPlannerModel((json.dumps(plan),)))
    preview = runtime.preview("Read the approved site")
    details = runtime.public_details(preview)
    assert list(details["operator_actions"].values())[0]["input"] == "https://example.com/report"
    assert not requests
    with pytest.raises(PermissionError):
        runtime.approve_digest(preview["id"], details["approval_digest"])
    runtime.approve_digest(preview["id"], details["approval_digest"], authorize_operator=True)
    stage = runtime.advance(preview["id"])
    runtime.approve_digest(preview["id"], runtime.public_details(stage)["approval_digest"])
    final = runtime.advance(preview["id"])
    assert [s["status"] for s in final["steps"]] == ["verified", "verified"]
    _, body = runtime.download(preview["id"], "note")
    assert b"Public evidence" in body and b"hidden()" not in body and b"https://example.com/report" in body
    assert len(requests) == 1


def test_web_private_dns_is_rejected_before_connection(monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(PermissionError):
        fetch("https://example.com/", {})


def test_public_https_supplements_certificate_trust_and_keeps_hostname_check(monkeypatch):
    import ssl

    checks = []
    trust = ssl.create_default_context()

    class Connection:
        def __init__(self, host, *, timeout, context):
            assert host == "example.com" and timeout == 10
            assert context is trust and context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED

        def request(self, method, path, *, body, headers):
            assert (method, path, body) == ("GET", "/", None)

        def getresponse(self):
            return SimpleNamespace(status=200, headers={"Content-Type": "text/plain"}, read=lambda limit: b"Example")

        def close(self):
            pass

    monkeypatch.setattr(research_web.ssl, "create_default_context", lambda: trust)
    monkeypatch.setattr(trust, "load_verify_locations", lambda *, cafile: checks.append(cafile))
    monkeypatch.setattr(research_web, "public_address", lambda host: "8.8.8.8")
    monkeypatch.setattr(research_web.http.client, "HTTPSConnection", Connection)
    assert fetch("https://example.com/", {}) == ("text/plain", b"Example")
    assert checks == [research_web.certifi.where()]


def test_notepad_rejects_restored_multi_document_window():
    window = SimpleNamespace(descendants=lambda *, control_type: [object(), object()] if control_type == "TabItem" else [])
    with pytest.raises(PermissionError, match="multiple documents"):
        NotepadTool._editor(window)
    assert NotepadTool().validate('{"action":"close-empty"}') == {"action": "close-empty"}


def test_brave_search_returns_links_without_leaking_key():
    def read(url, headers):
        assert url.startswith("https://api.search.brave.com/res/v1/web/search?")
        assert headers["X-Subscription-Token"] == "fixture-key"
        return "application/json", b'{"web":{"results":[{"url":"https://example.com","title":"Report"}]}}'

    result = WebResearch("fixture-key", reader=read).run("search-web", "test query")
    assert "https://example.com" in result and "fixture-key" not in result


def test_browser_submission_contract_and_desktop_surface():
    browser = BrowserTool(["https://example.com"])
    steps = [{"action": "navigate", "url": "https://example.com/form"},
             {"action": "fill", "selector": "#name", "value": "Sample"},
             {"action": "submit", "selector": "#send"}]
    with pytest.raises(ValueError, match="exact POST"):
        browser.validate(json.dumps({"steps": steps}), "browser-workflow")
    assert browser.validate(json.dumps({"steps": steps, "expect_text": "Confirmed", "request": {
        "url": "https://example.com/form", "method": "POST", "content_type": "application/x-www-form-urlencoded",
        "body": "name=Sample"}}), "browser-workflow")["steps"] == steps
    with pytest.raises(PermissionError):
        browser.validate('{"steps":[{"action":"navigate","url":"https://elsewhere.example/"}]}', "browser-workflow")
    assert NotepadTool().validate('{"action":"clear-editor"}') == {"action": "clear-editor"}
    with pytest.raises(ValueError):
        NotepadTool().validate('{"action":"shell","text":"calc"}')


def test_browser_upload_requires_exact_field_and_bytes():
    url = "https://example.com/form"
    expected = {"url": url, "content_type": "multipart/form-data", "body": "document"}
    content_type = "multipart/form-data; boundary=fixture"
    upload = {"name": "report.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-fixture"}
    data = (b"--fixture\r\nContent-Disposition: form-data; name=\"document\"; filename=\"report.pdf\"\r\n"
            b"Content-Type: application/pdf\r\n\r\n%PDF-fixture\r\n--fixture--\r\n")
    assert matches_submission(expected, url, "POST", content_type, data, upload)
    assert not matches_submission(expected, url, "POST", content_type, data.replace(b"%PDF-fixture", b"changed"), upload)
    assert not matches_submission(expected, url, "POST", content_type, data.replace(b"document", b"wrong"), upload)
    assert not matches_submission(expected, url + "?other", "POST", content_type, data, upload)


def test_browser_submission_claim_survives_restart_and_changed_task_identity(tmp_path):
    (tmp_path / "inputs").mkdir()
    browser = BrowserTool(["https://example.com"])
    spec = {"steps": [{"action": "navigate", "url": "https://example.com/form"},
                      {"action": "submit", "selector": "#send"}], "expect_text": "Confirmed", "request": {
        "url": "https://example.com/form", "method": "POST", "content_type": "application/x-www-form-urlencoded",
        "body": "name=Sample"}}
    first = LocalArtifacts(tmp_path, (), browser=browser)
    first.claim_browser_submission("browser-workflow", json.dumps(spec), "run-one/action")
    second = LocalArtifacts(tmp_path, (), browser=browser)
    spec["steps"][1]["selector"] = "#different"
    with pytest.raises(sqlite3.IntegrityError):
        second.claim_browser_submission("browser-workflow", json.dumps(spec), "run-two/another-action")
    spec["request"]["body"] = "name=Different"
    second.claim_browser_submission("browser-workflow", json.dumps(spec), "run-two/another-action")


def test_binary_drive_upload_and_gmail_send_readback():
    data = b"%PDF-test"
    payload = {"name": "report.pdf", "sha256": sha256(data).hexdigest(), "bytes": len(data)}
    message = EmailMessage()
    message["To"], message["Subject"] = "recipient@example.test", "Report"
    message.set_content("Body")
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()

    class Google:
        calls = []

        def _request(self, path, body=None, **options):
            self.calls.append((path, body is not None))
            if path.startswith("/upload/"):
                assert data in body and options["content_type"].startswith("multipart/related")
                return {"id": "file"}
            if path.endswith("fields=id,name,mimeType,trashed"):
                return {"id": "file", "name": "report.pdf", "mimeType": "application/pdf", "trashed": False}
            if path.endswith("alt=media"):
                return data
            if path == "/gmail/v1/users/me/drafts/send":
                assert body == {"id": "draft"}
                return {"id": "sent"}
            if "/drafts/" in path:
                return {"id": "draft", "message": {"raw": raw}}
            return {"id": "sent", "raw": raw, "labelIds": ["SENT"]}

    google = Google()
    assert workspace_creates.create(google, "upload-drive-binary", payload, "run/upload",
                                    binary_loader=lambda expected: data) == "file"
    assert workspace_creates.matches(google, "upload-drive-binary", "file", payload)
    envelope = {"draft_id": "draft", "to": "recipient@example.test", "subject": "Report", "body": "Body"}
    with pytest.raises(PermissionError):
        workspace_creates.create(google, "send-gmail-draft", {**envelope, "body": "Different"}, "run/send")
    valid_raw = raw
    raw = base64.urlsafe_b64encode(b"To: additional@example.test\r\n" + message.as_bytes()).decode()
    with pytest.raises(PermissionError):
        workspace_creates.create(google, "send-gmail-draft", envelope, "run/send")
    raw = valid_raw
    assert workspace_creates.create(google, "send-gmail-draft", envelope, "run/send") == "sent"
    assert workspace_creates.matches(google, "send-gmail-draft", "sent", envelope)
    assert google.calls.count(("/gmail/v1/users/me/drafts/send", True)) == 1


def test_operator_imports_only_supported_google_exports_and_attachments():
    class Google:
        def _request(self, path, **options):
            if "attachments/" in path:
                return b'{"data":"YWJj","size":3}'
            if "/export?" in path:
                return b"%PDF-fixture"
            return {"id": "message", "payload": {"parts": [
                {"filename": "report.pdf", "mimeType": "application/pdf", "body": {"attachmentId": "att", "size": 3}}]}}

    google = Google()
    assert workspace_reads.attachments(google, "message")[0]["id"] == "att"
    assert workspace_reads.google_file(google, {"kind": "gmail-attachment", "id": "message", "attachment": "att"},
                                      "report.pdf") == b"abc"
    assert workspace_reads.google_file(google, {"kind": "docs", "id": "doc"}, "report.pdf") == b"%PDF-fixture"
    with pytest.raises(ValueError):
        workspace_reads.google_file(google, {"kind": "docs", "id": "doc"}, "report.exe")
