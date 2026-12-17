"""Read-only Google transport for a separately consented integration profile."""

from collections.abc import Callable
from dataclasses import dataclass, field
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_RESPONSE = 128 * 1024
ROUTES = (
    re.compile(r"/drive/v3/files/[^/?]+\?alt=media"),
    re.compile(r"/v4/spreadsheets/[^/?]+/values/[^/?]+\?valueRenderOption=UNFORMATTED_VALUE"),
    re.compile(r"/calendar/v3/calendars/[^/?]+/events/[0-9a-f]{32}"),
)


def google_url(path: str) -> str:
    """Map fixed service routes to their documented HTTPS origins."""
    if path.startswith("/v4/spreadsheets/"):
        return "https://sheets.googleapis.com" + path
    if path == "/upload/drive/v3/files?uploadType=multipart&fields=id":
        return "https://www.googleapis.com" + path
    if path.startswith("/gmail/v1/users/me/"):
        return "https://gmail.googleapis.com" + path
    if path.startswith(("/drive/v3/files/", "/drive/v3/files?", "/calendar/v3/calendars/")):
        return "https://www.googleapis.com" + path
    if path == "/v1/userinfo":
        return "https://openidconnect.googleapis.com" + path
    raise PermissionError("Unsupported Google service route")


@dataclass(frozen=True)
class AccessGrant:
    """Produced by trusted OAuth wiring after validating the ID token and consent."""

    subject: str
    access_token: str = field(repr=False)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _send(request: Request, timeout: float, *, limit: int = MAX_RESPONSE) -> bytes:
    with build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
        return response.read(limit + 1)


class GoogleReadTransport:
    """Permit only the adapter's three read operations, with account rechecking."""

    def __init__(self, account_id: str, credentials: Callable[[], AccessGrant],
                 *, sender: Callable[[Request, float], bytes] = _send) -> None:
        if not account_id.strip():
            raise ValueError("Expected a verified Google subject")
        self.account_id = account_id
        self._credentials = credentials
        self._sender = sender

    def request(self, method: str, path: str, body: dict | None = None) -> dict:
        segments = [unquote(segment) for segment in path.partition("?")[0].split("/")[1:]]
        invalid_segment = any(segment in {"", ".", ".."} or "/" in segment or "\\" in segment
                              or any(ord(char) < 32 for char in segment) for segment in segments)
        if (invalid_segment or method != "GET" or body is not None or "#" in path or "\\" in path
                or any(ord(char) < 33 for char in path)
                or not any(route.fullmatch(path) for route in ROUTES)):
            raise PermissionError("Only approved Google read routes are available")
        grant = self._credentials()
        if grant.subject != self.account_id or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", grant.access_token):
            raise PermissionError("Google access token is missing or belongs to another account")
        request = Request(google_url(path), headers={
            "Authorization": "Bearer " + grant.access_token, "Accept": "application/json",
        })
        try:
            raw = self._sender(request, 10)
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError("Configured Google resource was not found") from None
            if exc.code in {401, 403}:
                raise PermissionError("Google rejected the configured access grant") from None
            raise ConnectionError(f"Google read failed ({exc.code})") from None
        except URLError:
            raise ConnectionError("Google read did not return") from None
        if len(raw) > MAX_RESPONSE:
            raise ValueError("Google response exceeded the size limit")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("Expected a Google JSON object")
        return value
