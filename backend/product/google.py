"""Account-bound Google Workspace request mappings with an injected transport.

The product HTTP server continues to use LocalWorkspace. This module never
opens a connection or obtains credentials on its own.
"""

from dataclasses import dataclass
import json
import re
from typing import Protocol
from urllib.parse import quote

from .provider import Fields, Observation


class Transport(Protocol):
    account_id: str

    def request(self, method: str, path: str, body: dict | None = None) -> dict: ...


@dataclass(frozen=True)
class WorkspaceResources:
    account_id: str
    report_id: str
    spreadsheet_id: str
    owned_range: str
    calendar_id: str

    def __post_init__(self) -> None:
        if not all(value and value == value.strip() for value in (
            self.account_id, self.report_id, self.spreadsheet_id, self.calendar_id,
        )) or self.calendar_id.casefold() == "primary":
            raise ValueError("Use explicit account-bound resource identifiers")
        cells = re.fullmatch(r"[^!]+!([A-Y])([1-9][0-9]*):([B-Z])([1-9][0-9]*)", self.owned_range)
        if not cells or ord(cells[3]) != ord(cells[1]) + 1 or cells[2] != cells[4]:
            raise ValueError("The owned range must identify exactly two adjacent cells on one row")


class GoogleWorkspace:
    mode = "google"

    def __init__(self, transport: Transport, resources: WorkspaceResources, *, writes_enabled: bool = False):
        if transport.account_id != resources.account_id:
            raise PermissionError("OAuth subject differs from configured account")
        self.account_id = resources.account_id
        self._transport = transport
        self._resources = resources
        self._writes_enabled = writes_enabled

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        if self._transport.account_id != self.account_id:
            raise PermissionError("Provider account has changed")
        if method != "GET" and not self._writes_enabled:
            raise PermissionError("Real writes require explicit enablement")
        return self._transport.request(method, path, body)

    def _sheet(self) -> str:
        return ("/v4/spreadsheets/" + quote(self._resources.spreadsheet_id, safe="")
                + "/values/" + quote(self._resources.owned_range, safe=""))

    def _calendar(self) -> str:
        return "/calendar/v3/calendars/" + quote(self._resources.calendar_id, safe="") + "/events"

    @staticmethod
    def _event_id(target: str) -> str:
        prefix, key = target.split(":", 1)
        if prefix != "calendar" or len(key) != 32 or any(char not in "0123456789abcdef" for char in key):
            raise ValueError("Invalid Calendar event locator")
        return key

    def read(self, target: str) -> Observation | None:
        try:
            if target == "drive:quarterly":
                path = "/drive/v3/files/" + quote(self._resources.report_id, safe="") + "?alt=media"
                # Only the fixture's bounded JSON report schema is supported.
                data = self._request("GET", path)
                fields = {"period": data["period"], "revenue": data["revenue"]}
                if not isinstance(fields["period"], str) or type(fields["revenue"]) is not int:
                    raise ValueError("Invalid report fields")
            elif target.startswith("sheets:"):
                data = self._request("GET", self._sheet() + "?valueRenderOption=UNFORMATTED_VALUE")
                values = data.get("values")
                if not isinstance(values, list) or len(values) != 1 or len(values[0]) != 2:
                    return None
                period, revenue = values[0]
                if not isinstance(period, str) or type(revenue) is not int:
                    return None
                fields = {"period": period, "revenue": revenue}
            elif target.startswith("calendar:"):
                event_id = self._event_id(target)
                data = self._request("GET", self._calendar() + "/" + event_id)
                if data.get("id") != event_id or data.get("status") != "confirmed" or data.get("attendees"):
                    return None
                fields = {"summary": data["summary"], "start": data["start"]["dateTime"],
                          "end": data["end"]["dateTime"], "timezone": data["start"]["timeZone"]}
                if data["end"].get("timeZone") != fields["timezone"]:
                    return None
            else:
                raise ValueError("Unsupported Google resource")
        except (FileNotFoundError, KeyError):
            return None
        # A private Calendar property is editable and deliberately never exposed
        # as attributable evidence. Revision is a content fingerprint, not an ETag.
        from hashlib import sha256
        revision = int(sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16], 16)
        return Observation(target, revision, fields, account_id=self.account_id, marker_eligible=False)

    def create(self, target: str, operation: str, fields: Fields) -> None:
        if not operation:
            raise ValueError("Missing operation identity")
        if target.startswith("sheets:") and set(fields) == {"period", "revenue"}:
            self._request("PUT", self._sheet() + "?valueInputOption=RAW",
                          {"values": [[fields["period"], fields["revenue"]]]})
        elif target.startswith("calendar:") and set(fields) == {"summary", "start", "end", "timezone"}:
            self._request("POST", self._calendar() + "?sendUpdates=none",
                          {"id": self._event_id(target), "summary": fields["summary"],
                           "start": {"dateTime": fields["start"], "timeZone": fields["timezone"]},
                           "end": {"dateTime": fields["end"], "timeZone": fields["timezone"]}})
        else:
            raise ValueError("Unsupported Google write or payload")
