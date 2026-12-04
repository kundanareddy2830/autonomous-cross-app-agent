from urllib.error import HTTPError

import pytest

from backend.llm.planning_model import MockPlannerModel, PlannerPrompt, ProviderError
from backend.product.google import GoogleWorkspace, WorkspaceResources
from backend.product.google_transport import AccessGrant, GoogleReadTransport, MAX_RESPONSE
from backend.product.planner_config import LimitedPlanner, hosted_planner


def test_mock_google_transport_binds_subject_and_get_routes():
    calls = []
    grant = AccessGrant("test-subject", "mock-token")

    def sender(request, timeout):
        calls.append((request.get_method(), request.full_url, request.get_header("Authorization"), timeout))
        return b'{"period":"Q4","revenue":42}'

    transport = GoogleReadTransport("test-subject", lambda: grant, sender=sender)
    profile = WorkspaceResources("test-subject", "report", "book", "Summary!A1:B1", "test-calendar")
    workspace = GoogleWorkspace(transport, profile)
    assert workspace.read("drive:quarterly").fields["revenue"] == 42
    assert calls == [("GET", "https://www.googleapis.com/drive/v3/files/report?alt=media", "Bearer mock-token", 10)]
    assert "mock-token" not in repr(grant)
    with pytest.raises(PermissionError, match="read routes"):
        transport.request("PUT", "/v4/spreadsheets/book/values/Summary!A1:B1")
    with pytest.raises(PermissionError, match="read routes"):
        transport.request("GET", "//unapproved.invalid/")
    with pytest.raises(PermissionError, match="read routes"):
        transport.request("GET", "/drive/v3/files/%2e%2e?alt=media")
    grant = AccessGrant("different-subject", "mock-token")
    with pytest.raises(PermissionError, match="another account"):
        workspace.read("drive:quarterly")
    assert len(calls) == 1


def test_mock_google_transport_does_not_echo_error_content():
    def deny(request, timeout):
        raise HTTPError(request.full_url, 401, "sensitive response", {}, None)

    token = lambda: AccessGrant("subject", "mock-token")
    transport = GoogleReadTransport("subject", token, sender=deny)
    with pytest.raises(PermissionError, match="rejected") as error:
        transport.request("GET", "/drive/v3/files/report?alt=media")
    assert "sensitive response" not in str(error.value)
    oversized = GoogleReadTransport("subject", token, sender=lambda request, timeout: b" " * (MAX_RESPONSE + 1))
    with pytest.raises(ValueError, match="size limit"):
        oversized.request("GET", "/drive/v3/files/report?alt=media")


def test_hosted_planner_requires_opt_in_and_bounded_requests():
    assert hosted_planner(False, None) is None
    for flag, limit in ((False, 2), (True, None), (True, 21)):
        with pytest.raises(ValueError, match="opt-in"):
            hosted_planner(flag, limit)
    planner = LimitedPlanner(MockPlannerModel(('{"applications":["sheets"]}',)), 1)
    prompt = PlannerPrompt("catalog", "mock goal", 1)
    assert planner.generate(prompt, timeout=1).content == '{"applications":["sheets"]}'
    with pytest.raises(ProviderError):
        planner.generate(prompt, timeout=1)
