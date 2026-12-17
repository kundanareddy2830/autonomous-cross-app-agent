import base64
from io import BytesIO
import json
import sqlite3
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import wave

import httpx
import pytest

from backend.llm.planning_model import MockPlannerModel
from backend.product import server
from backend.product.accounts import AccountError, Accounts, IDLE_AGE, SESSION_AGE
from backend.product.google_live import GoogleProvider, GoogleTarget
from backend.product.operator_tools import BrowserTool
from backend.product.voice import Transcriber

PASSWORD = "synthetic account passphrase"
MODEL = "whisper-large-v3-turbo"


def encoded_audio():
    buffer = BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, 16000, 160, "NONE", "not compressed"))
        audio.writeframes(bytes(320))
    return base64.b64encode(buffer.getvalue()).decode()


def test_sessions_expire_and_password_rotation_revokes_other_sessions(tmp_path):
    now = [1000]
    accounts = Accounts(tmp_path, now=lambda: now[0])
    first, cookie = accounts.register("alice@example.test", "Alice", PASSWORD)
    assert accounts.identity(cookie) == first
    with sqlite3.connect(accounts.path) as db:
        token = db.execute("SELECT token_hash FROM sessions").fetchone()[0]
        salt, password = db.execute("SELECT salt,hash FROM users").fetchone()
    assert token != cookie and len(salt) == 16 and len(password) == 32 and PASSWORD.encode() not in password
    with pytest.raises(AccountError, match="Invalid"):
        accounts.login(first.email, "incorrect")
    now[0] += IDLE_AGE + 1
    assert accounts.identity(cookie) is None
    _, cookie = accounts.login(first.email, PASSWORD)
    _, other = accounts.login(first.email, PASSWORD)
    with pytest.raises(AccountError, match="incorrect"):
        accounts.change_password(first, "invalid current", "new safe synthetic passphrase")
    fresh = accounts.change_password(first, PASSWORD, "new safe synthetic passphrase")
    assert accounts.identity(cookie) is None and accounts.identity(other) is None and fresh != cookie
    assert accounts.identity(fresh) == first
    for _ in range(24):
        now[0] += SESSION_AGE // 24
        current = accounts.identity(fresh)
    assert current is None
    for _ in range(6):
        with pytest.raises(AccountError) as exc:
            accounts.login(first.email, "wrong password")
        assert exc.value.status == 401
    with pytest.raises(AccountError) as exc:
        accounts.login(first.email, "wrong password")
    assert exc.value.status == 429


def test_accounts_never_adopt_legacy_storage(tmp_path):
    evidence = tmp_path / "existing.sqlite"
    evidence.write_bytes(b"legacy ledgers")
    with pytest.raises(ValueError, match="Existing data"):
        Accounts(tmp_path)
    assert evidence.read_bytes() == b"legacy ledgers"


def test_voice_bounds_consent_and_sanitizes_provider_failure():
    calls = []

    def transport(request):
        calls.append(request)
        assert request.url.path == "/openai/v1/audio/transcriptions"
        assert request.headers["Authorization"] == "Bearer fixture-token"
        assert b"RIFF" in request.content and b"whisper-large-v3-turbo" in request.content
        return httpx.Response(200 if len(calls) == 1 else 429, json={"text": "Synthetic transcript"})

    voice = Transcriber("fixture-token", transport=httpx.MockTransport(transport))
    payload = {"audio": encoded_audio(), "format": "audio/wav", "model": MODEL, "authorize_audio": True}
    with pytest.raises(AccountError, match="authorize"):
        voice.transcribe({**payload, "authorize_audio": False})
    with pytest.raises(AccountError, match="recording"):
        voice.transcribe({**payload, "audio": "aW52YWxpZA=="})
    assert not calls
    assert voice.transcribe(payload) == "Synthetic transcript"
    with pytest.raises(AccountError, match="rate limited"):
        voice.transcribe(payload)


def test_http_isolates_accounts_credentials_approvals_and_artifacts(tmp_path, monkeypatch):
    accounts = Accounts(tmp_path)
    alice, _ = accounts.register("alice@example.test", "Alice", PASSWORD)
    browser_state = tmp_path.parent / (tmp_path.name + "-browser.json")
    browser_state.write_text('{"cookies":[],"origins":[]}', encoding="utf-8")
    browser = BrowserTool(["https://example.com"], storage_state=browser_state)
    profile = GoogleTarget("owner", "owner@example.test", "private-project", "report", "sheet", 0,
                           "Sheet 1", 1, "synthetic@group.calendar.google.com", "a" * 32,
                           "2026-12-18T10:00:00+05:30", "2026-12-18T10:30:00+05:30", True)
    provider = GoogleProvider(profile, b"k" * 32, enable_gmail=True)
    model = MockPlannerModel(('{"kind":"answer","text":"Synthetic account reply."}',))
    voice = Transcriber("fixture-token", transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={"text": "Synthetic account audio"})))

    frontend = tmp_path / "frontend"
    frontend.mkdir()
    for name, _ in server.STATIC.values():
        (frontend / name).write_text(f"Startup bundle for {name}", encoding="utf-8")
    monkeypatch.setattr(server, "FRONTEND", frontend)

    bound = server.HTTPServer(("127.0.0.1", 0), server.BaseHTTPRequestHandler)
    port = bound.server_port
    origin = f"http://127.0.0.1:{port}"

    def factory(address, handler):
        bound.RequestHandlerClass = handler
        return bound

    monkeypatch.setattr(server, "HTTPServer", factory)
    thread = Thread(target=server.serve, args=(tmp_path, port), kwargs={
        "model": model, "accounts": True, "dynamic_workspace": True, "managed": True, "voice": voice,
        "integrations": {alice.id: (provider, browser, False)},
    }, daemon=True)
    thread.start()

    def call(path, body=None, *, auth=None, csrf=True, request_origin=origin):
        headers = {"Origin": request_origin, "Content-Type": "application/json", "X-Workspace-Auth": "1"}
        if auth:
            headers["Cookie"] = auth["cookie"]
            if csrf:
                headers["X-Workspace-CSRF"] = auth["csrf"]
        req = Request(origin + path, json.dumps(body).encode() if body is not None else None, headers)
        with urlopen(req, timeout=10) as response:
            if path.startswith("/api/artifact"):
                return response.read()
            data = json.load(response)
            cookie = response.headers.get("Set-Cookie")
            if cookie:
                assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
                data["cookie"] = cookie.split(";", 1)[0]
            return data

    def blocked(path, body=None, *, status=None, **options):
        with pytest.raises(HTTPError) as err:
            call(path, body, **options)
        if status:
            assert err.value.code == status
        return err.value.code

    try:
        assert call("/api/session")["profile"] is None
        (frontend / "product.js").write_text("Updated checkout", encoding="utf-8")
        with urlopen(origin + "/product.js", timeout=10) as asset:
            assert asset.read() == b"Startup bundle for product.js"
        blocked("/api/runs", status=401)
        blocked("/api/login", {"email": alice.email, "password": PASSWORD}, request_origin="https://example.test", status=403)
        active = call("/api/login", {"email": alice.email, "password": PASSWORD})
        other = call("/api/register", {"email": "bob@example.test", "name": "Bob", "password": PASSWORD})
        assert not call("/api/capabilities", auth=other)["connected_sources"]
        assert "browser-workflow" not in call("/api/capabilities", auth=other)["operator_tools"]
        assert "browser-workflow" in call("/api/capabilities", auth=active)["operator_tools"]
        caps = call("/api/capabilities", auth=active)
        assert caps["connected_sources"] and caps["gmail_enabled"] and caps["voice"]["available"]
        assert not caps["google_writes_enabled"] and not caps["gmail_send_enabled"]
        blocked("/api/google/connect", {}, auth=other, status=404)
        blocked("/api/operator/preview", {"tool": "browser-workflow", "recipe": {"steps": [
            {"action": "navigate", "url": "https://example.com/"}, {"action": "inspect"}]}}, auth=other, status=403)
        blocked("/api/conversations", auth={**other, "csrf": active["csrf"]}, status=401)
        blocked("/api/profile", {"name": "Forged", "theme": "dark"}, auth=active, csrf=False, status=403)
        assert call("/api/profile", {"name": "Alice L", "theme": "dark"}, auth=active)["profile"]["name"] == "Alice L"
        assert call("/api/session", auth=other)["profile"]["theme"] == "system"

        turn = call("/api/conversation", {"message": "Private synthetic question", "authorize_content": True}, auth=active)
        chat = turn["id"]
        blocked(f"/api/conversation/{chat}", auth=other, status=404)
        blocked("/api/conversation/rename", {"id": chat, "title": "Forged"}, auth=other, status=404)
        blocked("/api/conversation/delete", {"id": chat, "confirmed": True}, auth=other, status=404)
        call("/api/conversation/rename", {"id": chat, "title": "Private work"}, auth=active)
        assert call("/api/conversations", auth=active)["conversations"][0]["title"] == "Private work"
        call("/api/files", {"name": "alice.txt", "content_base64": "c3ludGhldGlj"}, auth=active)
        assert call("/api/files", auth=other)["files"] == []
        stage = call("/api/operator/preview", {"tool": "managed-file", "recipe": {"action": "mkdir", "path": "alice"}}, auth=active)
        run = stage["id"]
        blocked("/api/run/" + run, auth=other, status=404)
        grant = {"id": run, "digest": stage["approval_digest"], "authorize_operator": True}
        assert blocked("/api/approve", grant, auth=other) in {400, 404}
        call("/api/approve", grant, auth=active)
        assert call("/api/advance", {"id": run}, auth=active)["steps"][0]["status"] == "verified"
        artifact = f"/api/artifact/{run}/next-action"
        blocked(artifact, auth=other, status=404)
        assert b"alice" in call(artifact, auth=active)

        blocked("/api/voice", {"audio": encoded_audio(), "format": "audio/wav", "model": MODEL},
                auth=active, status=403)
        assert call("/api/voice", {"audio": encoded_audio(), "format": "audio/wav", "model": MODEL,
                                  "authorize_audio": True}, auth=other)["text"] == "Synthetic account audio"
        call("/api/logout", {}, auth=active)
        blocked("/api/conversations", auth=active, status=401)
        active = call("/api/login", {"email": alice.email, "password": PASSWORD})
        assert call("/api/conversations", auth=active)["conversations"][0]["title"] == "Private work"
        call("/api/conversation/delete", {"id": chat, "confirmed": True}, auth=active)
        call("/api/logout", {}, auth=active)
        active = call("/api/login", {"email": alice.email, "password": PASSWORD})
        blocked(f"/api/conversation/{chat}", auth=active, status=404)
        assert call("/api/runs", auth=active)["runs"][0]["id"] == run
        assert b"alice" in call(artifact, auth=active)
        assert call("/api/advance", {"id": run}, auth=active)["steps"][0]["status"] == "verified"
    finally:
        bound.shutdown()
        thread.join(timeout=10)
