"""Narrow Google provider for an explicitly configured single-writer workspace."""

from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request

from experiments.google_read_only_preflight import DRIVE, EMAIL, consent, verified_subject
from .commit_witness import Witness, bind_readback, issue
from .google_transport import _send, google_url
from .provider import Observation

SCOPES = ("openid", EMAIL, DRIVE, "https://www.googleapis.com/auth/calendar.events.owned")
GMAIL_READ = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_DRAFT = "https://www.googleapis.com/auth/gmail.compose"


class GoogleAccessDenied(PermissionError):
    """Recognized denial categories only. Provider text and details stay private."""

    def __init__(self, error: HTTPError):
        super().__init__("Google denied access to the configured resource")
        self.status = error.code
        known = {"SERVICE_DISABLED", "accessNotConfigured", "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
                 "insufficientPermissions", "forbidden", "domainPolicy", "PERMISSION_DENIED"}
        try:
            failure = json.loads(error.read(16_384)).get("error", {})
            reasons = [failure.get("status")]
            for key in ("errors", "details"):
                reasons.extend(item.get("reason") for item in failure.get(key, []) if isinstance(item, dict))
            self.reasons = sorted({reason for reason in reasons if isinstance(reason, str) and reason in known})
        except (OSError, ValueError, TypeError, AttributeError, RecursionError):
            self.reasons = []
        finally:
            error.close()


class GoogleReadFailure(ConnectionError):
    """A failed read with a safe upstream status and no provider payload."""

    def __init__(self, status: int):
        super().__init__("Google could not complete the read.")
        self.status = status


@dataclass(frozen=True)
class GoogleTarget:
    subject: str
    email: str
    project_id: str
    report_id: str
    spreadsheet_id: str
    sheet_id: int
    sheet_title: str
    row: int
    calendar_id: str
    event_id: str
    start: str
    end: str
    exclusive_writer: bool

    def __post_init__(self):
        for value in (self.subject, self.project_id, self.report_id, self.spreadsheet_id):
            if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
                raise ValueError("Invalid account, project or file identity")
        if (not re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+", self.email)
                or not re.fullmatch(r"[A-Za-z0-9._+-]+@group\.calendar\.google\.com", self.calendar_id)
                or not re.fullmatch(r"[A-Za-z0-9_ -]+", self.sheet_title)
                or type(self.sheet_id) is not int or self.sheet_id < 0
                or type(self.row) is not int or not 1 <= self.row <= 1000
                or not re.fullmatch(r"[0-9a-f]{32}", self.event_id)):
            raise ValueError("Configure a dedicated tab, row and secondary Calendar event ID")
        start, end = datetime.fromisoformat(self.start), datetime.fromisoformat(self.end)
        if start.utcoffset() is None or end.utcoffset() is None or not start < end:
            raise ValueError("Configure an ordered, offset-qualified event window")


class GoogleProvider:
    mode = "google"

    def __init__(self, config: GoogleTarget, key: bytes, client_path: Path | None = None, *, sender=_send,
                 enable_gmail: bool = False, enable_gmail_send: bool = False):
        if len(key) < 32:
            raise ValueError("Provide a persistent private witness key of at least 32 bytes")
        self.config, self.account_id, self.client_path = config, config.subject, client_path
        self._key, self._sender, self._token = key, sender, None
        self.enable_gmail = enable_gmail
        self.enable_gmail_send = enable_gmail and enable_gmail_send
        self.binding = sha256(json.dumps(asdict(config), sort_keys=True).encode() + sha256(key).digest()).hexdigest()
        self.sheet_target = f"sheets:{config.spreadsheet_id}:{config.sheet_id}:{config.row}"
        self.calendar_target = f"calendar:{config.calendar_id}:{config.event_id}"
        self.book = "/v4/spreadsheets/" + quote(config.spreadsheet_id, safe="")
        self.calendar = "/calendar/v3/calendars/" + quote(config.calendar_id, safe="") + "/events"
        self.event_url = self.calendar + "/" + config.event_id
        self.range_url = self.book + "/values/" + quote(f"'{config.sheet_title}'!A{config.row}:C{config.row}", safe="")

    @property
    def connected(self):
        return self._token is not None

    def connect(self):
        if self.client_path is None:
            raise ValueError("No local Desktop OAuth client configured")
        try:
            client = json.loads(self.client_path.read_bytes())["installed"]
            if client["project_id"] != self.config.project_id:
                raise ValueError("OAuth project mismatch")
            scopes = (*SCOPES, GMAIL_READ, GMAIL_DRAFT) if self.enable_gmail else SCOPES
            token = consent(client, self.config.email, scopes)
            self.accept_token(token)
        except GoogleAccessDenied:
            self.disconnect()
            raise
        except (OSError, KeyError, ValueError):
            self.disconnect()
            raise ValueError("Google connection failed. Check consent, account and existing Picker grants.") from None

    def disconnect(self):
        self._token = None

    def accept_token(self, token: str):
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
            raise ValueError("Invalid Google credential")
        self._token = token
        try:
            identity = verified_subject(self._request("/v1/userinfo"), self.config.email)
            if identity != self.account_id:
                raise ValueError("Google account does not match the resource profile")
            for file_id in (self.config.report_id, self.config.spreadsheet_id):
                meta = self._request(f"/drive/v3/files/{quote(file_id, safe='')}?fields=id,ownedByMe,trashed")
                if meta.get("id") != file_id or meta.get("ownedByMe") is not True or meta.get("trashed") is not False:
                    raise ValueError("The dedicated account must own both selected files")
            self.check_destinations()
            self.read("drive:quarterly")
        except Exception:
            self.disconnect()
            raise

    def _request(self, path, body=None, *, content_type="application/json", raw_response=False):
        if not self.connected:
            raise PermissionError("Connect the approved Google account first")
        if path.startswith("/gmail/") and not self.enable_gmail:
            raise PermissionError("Gmail consent is unavailable")
        if (path.startswith("/gmail/") and body is not None and path != "/gmail/v1/users/me/drafts"
                and not (self.enable_gmail_send and path == "/gmail/v1/users/me/drafts/send")):
            raise PermissionError("This Gmail mutation is not enabled")
        request = Request(google_url(path), method="POST" if body is not None else "GET",
                          data=body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None,
                          headers={"Authorization": "Bearer " + self._token, "Content-Type": content_type,
                                   "Cache-Control": "no-cache"})
        try:
            if raw_response and self._sender is _send:
                raw = _send(request, 10, limit=2_000_000)
            else:
                raw = self._sender(request, 10)
        except HTTPError as exc:
            if exc.code == 401:
                self.disconnect()
                raise PermissionError("Google authorization expired. Reconnect before resuming.") from None
            if exc.code == 403:
                raise GoogleAccessDenied(exc) from None
            if exc.code == 404:
                raise FileNotFoundError("Configured Google object was not found") from None
            if body is None:
                exc.close()
                raise GoogleReadFailure(exc.code) from None
            raise ConnectionError("Google request outcome could not be established") from None
        except (URLError, TimeoutError):
            raise ConnectionError("Google request outcome could not be established") from None
        try:
            if len(raw) > (2_000_000 if raw_response else 131072):
                raise ValueError
            if raw_response:
                return raw
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError
            return value
        except ValueError:
            raise ConnectionError("Google returned an unusable response") from None

    def check_destinations(self):
        properties = self._request(self.book + "?fields=sheets(properties(sheetId,title))")
        if not any(s.get("properties") == {"sheetId": self.config.sheet_id, "title": self.config.sheet_title}
                   for s in properties.get("sheets", [])):
            raise PermissionError("Google Sheet tab identity changed")
        calendar = self._request(self.calendar + "?maxResults=1&fields=accessRole")
        if calendar.get("accessRole") != "owner":
            raise PermissionError("Dedicated Calendar ownership could not be verified")

    def empty(self, target):
        if target == self.sheet_target:
            values = self._request(self.range_url + "?valueRenderOption=FORMULA").get("values", [])
            return not any(values)
        if target == self.calendar_target:
            try:
                self._request(self.event_url)
            except FileNotFoundError:
                return True
            return False
        raise PermissionError("Target is outside the configured scope")

    def read(self, target):
        if target == "drive:quarterly":
            data = self._request(f"/drive/v3/files/{quote(self.config.report_id, safe='')}?alt=media")
            if (not isinstance(data.get("period"), str) or not 1 <= len(data["period"]) <= 80
                    or type(data.get("revenue")) is not int or abs(data["revenue"]) >= 2**53):
                raise ValueError("Drive report requires a short period and a Sheets-safe integer revenue")
            fields = {name: data[name] for name in ("period", "revenue")}
            revision = int(sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16], 16)
            return Observation(target, revision, fields, account_id=self.account_id)
        if target == self.sheet_target:
            values = self._request(self.range_url + "?valueRenderOption=UNFORMATTED_VALUE").get("values", [])
            if len(values) != 1 or len(values[0]) != 3:
                return None
            period, revenue, marker = values[0]
            try:
                witness = Witness(**json.loads(marker))
            except (TypeError, ValueError):
                return None
            observed = Observation(target, 0, {"period": period, "revenue": revenue}, account_id=self.account_id)
            return bind_readback(self._key, observed, witness,
                                 protected_atomic_snapshot=self.config.exclusive_writer is True)
        if target == self.calendar_target:
            try:
                event = self._request(self.event_url)
                if (event["id"] != self.config.event_id or event["status"] != "confirmed" or event.get("attendees")):
                    return None
                fields = {"summary": event["summary"]}
                for bound in ("start", "end"):
                    actual = datetime.fromisoformat(event[bound]["dateTime"])
                    configured = getattr(self.config, bound)
                    if actual.utcoffset() is None or actual != datetime.fromisoformat(configured):
                        return None
                    fields[bound] = configured
            except (FileNotFoundError, KeyError, TypeError, ValueError):
                return None
            return Observation(target, 0, fields, account_id=self.account_id)
        raise PermissionError("Target is outside the configured scope")

    def create(self, target, operation, fields):
        if self.config.exclusive_writer is not True or not operation:
            raise PermissionError("Qualified exclusive writer and durable operation required")
        if target == self.sheet_target and set(fields) == {"period", "revenue"}:
            marker = json.dumps(asdict(issue(self._key, self.account_id, target, operation, fields)))
            self._request(self.book + ":batchUpdate", {"requests": [{"updateCells": {
                "start": {"sheetId": self.config.sheet_id, "rowIndex": self.config.row - 1, "columnIndex": 0},
                "rows": [{"values": [{"userEnteredValue": {"stringValue": fields["period"]}},
                                    {"userEnteredValue": {"numberValue": fields["revenue"]}},
                                    {"userEnteredValue": {"stringValue": marker}}]}],
                "fields": "userEnteredValue",
            }}]})
        elif target == self.calendar_target and set(fields) == {"summary", "start", "end"}:
            if any(fields[k] != getattr(self.config, k) for k in ("start", "end")):
                raise PermissionError("Calendar window differs from the configured scope")
            self._request(self.calendar + "?sendUpdates=none", {
                "id": self.config.event_id, "summary": fields["summary"],
                **{k: {"dateTime": fields[k]} for k in ("start", "end")},
            })
        else:
            raise PermissionError("Unsupported Google mutation")
