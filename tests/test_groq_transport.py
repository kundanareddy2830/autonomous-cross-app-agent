import json

import httpx
import pytest

from backend.llm.groq_transport import ENDPOINT
from backend.llm.planning_model import PlannerPrompt, ProviderError
from backend.product.planner_config import hosted_planner


@pytest.mark.parametrize("status,category", [
    (200, None), (401, "provider_authentication"), (403, "provider_model_access"),
    (429, "provider_quota_or_rate_limit"), (503, "provider_unavailable"),
    (307, "provider_unavailable"), (0, "provider_timeout"),
])
def test_configured_groq_sdk_offline(monkeypatch, status, category):
    calls = []

    def handle(transport, request):
        calls.append(str(request.url))
        assert request.method == "POST" and str(request.url) == ENDPOINT
        assert request.headers["Authorization"] == "Bearer offline-test"
        assert request.extensions["timeout"]["read"] == 7
        data = json.loads(request.content)
        assert data["model"] == "openai/gpt-oss-20b"
        assert data["response_format"] == {"type": "json_object"}
        assert data["max_completion_tokens"] == 4096
        if status == 0:
            raise httpx.ReadTimeout("sensitive")
        envelope = {"choices": [{"finish_reason": "stop", "message": {"content": '{"tasks":[]}'}}],
                    "usage": {"total_tokens": 173}}
        if status != 200:
            envelope = {"error": {"code": "model_permission_blocked" if status == 403 else None,
                                  "message": "sensitive"}}
        return httpx.Response(status, content=json.dumps(envelope).encode(),
                              headers={"location": "https://other.invalid/"} if status == 307 else {})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    for name, value in {"ENDPOINT": ENDPOINT, "MODEL": "openai/gpt-oss-20b", "API_KEY": "offline-test"}.items():
        monkeypatch.setenv("PPAE_LLM_" + name, value)
    planner = hosted_planner(True, 1)
    prompt = PlannerPrompt("JSON", "private", 1)
    if category:
        with pytest.raises(ProviderError) as failure:
            planner.generate(prompt, timeout=7)
        assert str(failure.value) == category
        assert getattr(failure.value, "upstream_status", None) == (status or None)
    else:
        reply = planner.generate(prompt, timeout=7)
        assert reply.content == '{"tasks":[]}' and reply.usage.total_tokens == 173
    with pytest.raises(ProviderError):
        planner.generate(prompt, timeout=7)
    assert calls == [ENDPOINT]


def test_long_workflow_transport_keeps_bounded_reasoning_and_reports_truncation(monkeypatch):
    def handle(transport, request):
        payload = json.loads(request.content)
        assert payload["max_completion_tokens"] == 8192 and payload["reasoning_effort"] == "low"
        contract = payload["response_format"]["json_schema"]
        assert contract["strict"] and contract["schema"]["additionalProperties"] is False
        assert set(contract["schema"]["required"]) == {"tasks", "unsupported", "reply"}
        return httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {"content": "partial"}}],
                                         "usage": {"total_tokens": 8192}})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    for name, value in {"ENDPOINT": ENDPOINT, "MODEL": "openai/gpt-oss-20b", "API_KEY": "offline-test"}.items():
        monkeypatch.setenv("PPAE_LLM_" + name, value)
    model = hosted_planner(True, 1)
    with pytest.raises(ProviderError, match="provider_output_limit") as failure:
        model.generate_workflow(PlannerPrompt("JSON", "synthetic", 1), timeout=7)
    assert failure.value.usage.total_tokens == 8192
    with pytest.raises(ProviderError, match="provider_unavailable"):
        model.generate_workflow(PlannerPrompt("JSON", "synthetic", 2), timeout=7)


def test_groq_bad_request_diagnostics_do_not_echo_provider_text(monkeypatch):
    from backend.product.dynamic import WorkspacePlannerPrompt

    def handle(transport, request):
        payload = json.loads(request.content)
        assert payload["response_format"]["json_schema"]["schema"]["properties"]["reply"] == {"type": "null"}
        assert not payload.get("stream")
        return httpx.Response(400, json={"error": {"code": "invalid_value", "message":
                               "Invalid response_format: PRIVATE SOURCE CONTENT"}})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    for name, value in {"ENDPOINT": ENDPOINT, "MODEL": "openai/gpt-oss-20b", "API_KEY": "offline-test"}.items():
        monkeypatch.setenv("PPAE_LLM_" + name, value)
    planner = hosted_planner(True, 1)
    with pytest.raises(ProviderError, match="provider_invalid_request") as failure:
        planner.generate_workflow(WorkspacePlannerPrompt("JSON", "PRIVATE GOAL", 1, True), timeout=7)
    diagnostic = failure.value.upstream_diagnostics
    assert failure.value.upstream_status == 400
    assert diagnostic["error_code"] == "invalid_value"
    assert diagnostic["request"]["reply_schema_type"] == "null"
    assert "structured output" in diagnostic["message_summary"]
    assert "PRIVATE" not in json.dumps(diagnostic) and "offline-test" not in json.dumps(diagnostic)


def test_strict_groq_rejection_falls_back_once_and_validates_plan(monkeypatch, tmp_path):
    from backend.product.dynamic import DynamicRuntime
    from backend.product.local_artifacts import LocalArtifacts

    formats = []

    def handle(transport, request):
        formats.append(json.loads(request.content)["response_format"]["type"])
        if len(formats) == 1:
            return httpx.Response(400, json={"error": {"message": "Invalid request"}})
        proposal = {"tasks": [{"id": "note", "title": "Operations note", "tool": "write-txt",
                               "inputs": [], "arguments": "Check the inventory before dispatch."}],
                    "unsupported": [], "reply": None}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps(proposal)}}]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    for name, value in {"ENDPOINT": ENDPOINT, "MODEL": "openai/gpt-oss-20b", "API_KEY": "offline-test"}.items():
        monkeypatch.setenv("PPAE_LLM_" + name, value)
    (tmp_path / "inputs").mkdir()
    runtime = DynamicRuntime(tmp_path, LocalArtifacts(tmp_path, ()), hosted_planner(True, 2))
    run = runtime.preview("Write a local operations note")
    assert [step["status"] for step in run["steps"]] == ["needs-approval"]
    assert formats == ["json_schema", "json_object"]
