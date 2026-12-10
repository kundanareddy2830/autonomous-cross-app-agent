"""One-time local Google preflight. Tokens stay in process memory."""

import argparse
import base64
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import sys
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import Request
import webbrowser

from backend.product.google_transport import _send, google_url

ROOT = Path("results/google-conformance-preparation")
DRIVE = "https://www.googleapis.com/auth/drive.file"
CALENDAR = "https://www.googleapis.com/auth/calendar.events.owned.readonly"
EMAIL = "https://www.googleapis.com/auth/userinfo.email"
TOKEN = "https://oauth2.googleapis.com/token"
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def callback_code(path, state, picked):
    uri = urlsplit(path)
    query = parse_qs(uri.query)
    require(uri.path == "/oauth/callback", "Unexpected callback path")
    require(len(query.get("state", [])) == 1 and compare_digest(query["state"][0].encode(), state.encode()),
            "Callback state mismatch")
    require("error" not in query and len(query.get("code", [])) == 1, "Google consent did not succeed")
    if picked:
        require(len(query.get("picked_file_ids", [])) == 1
                and sorted(query["picked_file_ids"][0].split(",")) == sorted(picked),
                "Picker selection differs from the two approved files")
    return query["code"][0]


def fetch(request):
    raw = _send(request, 10)
    require(len(raw) <= 128 * 1024, "Response exceeded preflight size limit")
    return json.loads(raw)


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")


def verified_subject(identity: dict, email: str) -> str:
    """Bind to the HTTPS Google UserInfo response for this access token."""
    require(identity.get("email") == email and identity.get("email_verified") is True
            and isinstance(identity.get("sub"), str) and identity["sub"], "Google identity differs")
    return identity["sub"]


def consent(client, email, scopes, picked=()):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if urlsplit(self.path).path != "/oauth/callback":
                self.send_error(404)
                return
            try:
                require(self.headers.get("Host") == f"127.0.0.1:{server.server_port}", "Callback host mismatch")
                result["code"] = callback_code(self.path, state, picked)
                message = b"Consent received. Return to the task window."
            except ValueError:
                result["error"] = True
                message = b"Consent declined or callback validation failed. Return to the task window."
            self.send_response(400 if result.get("error") else 200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(message)

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/oauth/callback"
        args = {"client_id": client["client_id"], "redirect_uri": redirect,
                "response_type": "code", "scope": " ".join(scopes), "state": state,
                "code_challenge": pkce_challenge(verifier), "code_challenge_method": "S256",
                "login_hint": email, "access_type": "online", "prompt": "consent"}
        if picked:
            args.update(trigger_onepick="true", allow_multiple="true", file_ids=",".join(picked))
        if picked:
            banner = "Opening two-file Picker."
        elif scopes and all(scope.startswith("https://www.googleapis.com/auth/gmail.") for scope in scopes):
            banner = "Opening Gmail consent for the requested Gmail scopes."
        elif CALENDAR in scopes:
            banner = "Opening identity and read-only Calendar consent."
        else:
            banner = "Opening Google consent for the requested scopes."
        print(banner, flush=True)
        require(webbrowser.open(AUTH + "?" + urlencode(args)), "System browser did not open")
        deadline = monotonic() + 300
        server.timeout = 1
        while not result and monotonic() < deadline:
            server.handle_request()
    require("code" in result, "Consent timed out or failed validation")
    form = urlencode({"code": result["code"], "client_id": client["client_id"],
                      "client_secret": client["client_secret"], "code_verifier": verifier,
                      "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
    token = fetch(Request(TOKEN, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"}))
    require(set(token.get("scope", "").split()) == set(scopes), "Unexpected OAuth token scopes")
    require(token.get("token_type", "").lower() == "bearer", "Unexpected OAuth token type")
    return token["access_token"]


def get(url, token):
    return fetch(Request(url, method="GET", headers={"Authorization": "Bearer " + token}))


def checked_get(stage, url, token):
    try:
        return get(url, token)
    except HTTPError as exc:
        raise ValueError(f"{stage} returned HTTP {exc.code}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, default=ROOT / "preflight-targets.DRAFT.json")
    parser.add_argument("--draft", type=Path, default=ROOT / "approval-profile.DRAFT.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "Use a fresh local output path")
    p = json.loads(args.targets.read_text(encoding="utf-8"))
    draft = json.loads(args.draft.read_text(encoding="utf-8"))
    newest = max((Path.home() / "Downloads").glob("client_secret*.json"), key=lambda file: file.stat().st_mtime)
    client = json.loads(newest.read_text(encoding="utf-8"))["installed"]
    require(client["project_id"] == p["project_id"], "Desktop client project differs")
    email = p["expected_account"]
    calendar_token = consent(client, email, ("openid", EMAIL, CALENDAR))
    identity = checked_get("Google UserInfo", google_url("/v1/userinfo"), calendar_token)
    subject = verified_subject(identity, email)
    print("Verified dedicated Google account at the launcher identity endpoint.", flush=True)
    files = (p["report_id"], p["spreadsheet_id"])
    drive_token = consent(client, email, (DRIVE,), files)
    drive = "https://www.googleapis.com/drive/v3/"
    print("Picker returned both approved IDs. Checking read permissions.", flush=True)
    user = checked_get("Drive account", drive + "about?fields=user(emailAddress)", drive_token)
    require(user.get("user", {}).get("emailAddress") == email, "Picker authorized a different account")
    for file_id, mime in zip(files, (None, "application/vnd.google-apps.spreadsheet")):
        stage = "Spreadsheet Drive metadata" if mime else "Synthetic file Drive metadata"
        meta = checked_get(stage, drive + "files/" + quote(file_id, safe="") + "?fields=id,ownedByMe,trashed,mimeType", drive_token)
        require(meta.get("id") == file_id and meta.get("ownedByMe") is True and meta.get("trashed") is False,
                "Selected file ownership or identity differs")
        require(meta.get("mimeType") == mime if mime else not meta.get("mimeType", "").startswith("application/vnd.google-apps."),
                "Selected file type differs")
    source = checked_get("Synthetic file content", drive + "files/" + quote(files[0], safe="") + "?alt=media", drive_token)
    require(source == draft["profile"]["expected_source"] and type(source.get("revenue")) is int,
            "Drive JSON differs from the approved synthetic input")
    path = "/v4/spreadsheets/" + quote(files[1], safe="")
    query = "?fields=sheets(properties(sheetId,title))"
    sheet = google_url(path)
    metadata = checked_get("Canonical Sheets tab metadata", sheet + query, drive_token)
    require(any(s["properties"]["sheetId"] == p["sheet_id"] and s["properties"]["title"] == p["sheet_title"]
                for s in metadata["sheets"]), "Sheet tab identity differs")
    cells = checked_get("Reserved Sheet range", sheet + "/values/" + quote(f"'{p['sheet_title']}'!A2:C10", safe="")
                        + "?valueRenderOption=FORMULA", drive_token)
    require(not any(cells.get("values", [])), "Reserved Sheet cells are occupied")
    calendar = "https://www.googleapis.com/calendar/v3/calendars/" + quote(p["calendar_id"], safe="") + "/events"
    listing = checked_get("Calendar ownership", calendar + "?maxResults=1&fields=accessRole", calendar_token)
    require(listing.get("accessRole") == "owner", "Calendar ownership was not confirmed")
    for trial in draft["profile"]["trials"]:
        try:
            get(calendar + "/" + trial["event_id"], calendar_token)
        except HTTPError as exc:
            if exc.code != 404:
                raise
        else:
            raise ValueError("A reserved Calendar event already exists")
    print("Canonical resource and reserved-target checks passed.", flush=True)
    draft["profile"].update({key: p[key] for key in
                            ("report_id", "spreadsheet_id", "sheet_id", "sheet_title", "calendar_id")})
    draft["profile"].update(subject=subject, exclusive_writer=False)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(draft, output, indent=2)
        output.write("\n")
    print("Read-only preflight passed. Filled draft saved with exclusive_writer=false.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        sys.exit(f"Google preflight stopped at HTTP {exc.code}. No response body logged.")
    except (ValueError, OSError, KeyError) as exc:
        if type(exc) is ValueError:
            sys.exit(str(exc))
        sys.exit(f"Google preflight stopped ({type(exc).__name__}).")
