import json
from urllib.parse import parse_qs, urlsplit

import pytest

from backend.product.google_transport import AccessGrant, GoogleReadTransport, _NoRedirect
from experiments import google_read_only_preflight as oauth
from experiments.live_workspace_comparison import GoogleHTTP, Trial, TrialPort


def test_sheets_read_and_atomic_write_use_sheets_service_host():
    calls = []

    def sender(request, timeout):
        calls.append(request)
        return b'{"sub":"sandbox"}' if len(calls) == 1 else b'{}'

    fields = {"period": "Q4", "revenue": 42}
    profile = dict(subject="sandbox", spreadsheet_id="book", sheet_id=0, sheet_title="Test",
                   calendar_id="calendar", call_budget=6, expected_source=fields, exclusive_writer=True)
    trial = Trial("ppae-atomic", "clean", 2, "2" * 32)
    http = GoogleHTTP("mock-token", "sandbox", sender=sender)
    port = TrialPort(http.request, profile, trial, b"x" * 32, lambda event: None)
    operation = "sheet/" + trial.event_id
    port.create(port.target, operation, fields)
    port.read(port.target)
    transport = GoogleReadTransport("sandbox", lambda: AccessGrant("sandbox", "mock-token"), sender=sender)
    transport.request("GET", port.range_path())
    identity, write, read, product_read = calls
    assert identity.full_url == "https://openidconnect.googleapis.com/v1/userinfo"
    assert write.full_url == "https://sheets.googleapis.com/v4/spreadsheets/book:batchUpdate"
    assert write.get_method() == "POST"
    update, = json.loads(write.data)["requests"]
    cells = update["updateCells"]["rows"][0]["values"]
    assert len(cells) == 3
    assert json.loads(cells[2]["userEnteredValue"]["stringValue"])["operation"] == operation
    for request in (read, product_read):
        assert urlsplit(request.full_url).netloc == "sheets.googleapis.com"
        assert request.get_method() == "GET"
    assert _NoRedirect().redirect_request(write, None, 307, "", {}, "https://other.example") is None


@pytest.mark.parametrize("query", ["state=bad&code=x", "state=s&state=s&code=x",
                                  "state=s&error=access_denied", "state=s&code=x&picked_file_ids=a,c"])
def test_oauth_rejects_invalid_callbacks(query):
    with pytest.raises(ValueError):
        oauth.callback_code("/oauth/callback?" + query, "s", ("a", "b"))


def test_oauth_accepts_exact_file_selection_and_sends_get_only(monkeypatch):
    assert oauth.callback_code("/oauth/callback?state=s&code=x&picked_file_ids=b,a", "s", ("a", "b")) == "x"

    def sender(request):
        assert request.get_method() == "GET"
        assert request.data is None
        assert parse_qs(urlsplit(request.full_url).query) == {"valueRenderOption": ["FORMULA"]}
        return {}

    monkeypatch.setattr(oauth, "fetch", sender)
    oauth.checked_get("reserved cells", "https://sheets.googleapis.com/v4/spreadsheets/book/values/A2:C10"
                      "?valueRenderOption=FORMULA", "mock-token")


def test_oauth_pkce_s256_and_verified_subject():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert oauth.pkce_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    account = {"email": "sandbox@example.test", "email_verified": True, "sub": "stable-id"}
    assert oauth.verified_subject(account, account["email"]) == "stable-id"
    with pytest.raises(ValueError, match="identity"):
        oauth.verified_subject(dict(account, email_verified=False), account["email"])
