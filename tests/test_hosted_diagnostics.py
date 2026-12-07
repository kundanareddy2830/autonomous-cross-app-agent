import io
import json
from urllib.error import HTTPError

import pytest

from backend.llm.hosted import HostedPlannerModel
from backend.llm.planning_model import PlannerPrompt, ProviderError


@pytest.mark.parametrize("status,code,category", [
    (401, "invalid_api_key", "provider_authentication"),
    (403, None, "provider_access_denied"),
    (404, "model_not_found", "provider_model_access"),
    (403, "model_permission_blocked_org", "provider_model_access"),
    (429, None, "provider_quota_or_rate_limit"),
    (400, "invalid_parameter", "provider_invalid_request"),
    (400, "json_validate_failed", "invalid_provider_response"),
    (504, None, "provider_timeout"),
    (503, None, "provider_unavailable"),
])
def test_safe_http_diagnostics(status, code, category):
    def fail(request, timeout):
        body = json.loads(request.data)
        assert body["model"] == "openai/gpt-oss-20b"
        assert body["response_format"] == {"type": "json_object"}
        assert body["max_completion_tokens"] == 4096
        payload = json.dumps({"error": {"code": code, "message": "private objective"}}).encode()
        raise HTTPError(request.full_url, status, "private reason", {}, io.BytesIO(payload))

    model = HostedPlannerModel(endpoint="https://example.invalid/chat/completions",
                               model="openai/gpt-oss-20b", api_key="private-key", transport=fail)
    with pytest.raises(ProviderError) as caught:
        model.generate(PlannerPrompt("Return JSON", "private objective", 1), timeout=1)
    assert str(caught.value) == category
    assert caught.value.upstream_status == status


def test_preview_returns_allowlisted_diagnostic(tmp_path, monkeypatch):
    from backend.product import server

    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / "note.txt").write_text("private file")
    objective = "private objective"
    captured = {}

    def fail(request, timeout):
        raise HTTPError(request.full_url, 401, "private reason", {},
                        io.BytesIO(b'{"error":{"message":"private authorization header"}}'))

    class OfflineServer:
        def __init__(self, address, handler):
            self.handler = handler

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def serve_forever(self):
            handler = object.__new__(self.handler)
            from email.message import Message
            body = json.dumps({"goal": objective}).encode()
            handler.headers = Message()
            for key, value in {"Host": "127.0.0.1:8766", "Origin": "http://127.0.0.1:8766",
                               "Content-Type": "application/json", "Content-Length": str(len(body))}.items():
                handler.headers[key] = value
            handler.path = "/api/preview"
            handler.rfile = io.BytesIO(body)
            handler.result = lambda payload, status=200: captured.update(status=status, payload=payload)
            handler.do_POST()

    monkeypatch.setattr(server, "HTTPServer", OfflineServer)
    model = HostedPlannerModel(endpoint="https://example.invalid/chat", model="test", api_key="private-key",
                               transport=fail)
    server.serve(tmp_path, 8766, model=model, local_inputs=("note.txt",))
    assert captured == {"status": 502, "payload": {"error": "Planning failed: provider_authentication (upstream HTTP 401)",
                        "category": "provider_authentication", "upstream_status": 401}}
