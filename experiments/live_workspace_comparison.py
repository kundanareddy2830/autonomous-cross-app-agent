"""Bounded Drive â†’ Sheets â†’ Calendar conformance comparison.

No network activity is performed at import. The live CLI checks owner approval
before authenticating. Mock tests use the same request and scoring functions.
"""

import argparse
from collections.abc import Callable
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from time import perf_counter_ns
from urllib.parse import quote
from urllib.request import Request

from backend.product.commit_witness import Witness, bind_readback, issue
from backend.product.google_transport import _send
from backend.product.provider import Observation
from backend.product.recovery import RecoveryPolicy
from experiments.published_recovery_comparison import LimboPort, load_guard

ARMS = ("limbo-normal", "ppae-atomic", "limbo-atomic")
FAULTS = {"clean", "before-commit", "after-commit"}


@dataclass(frozen=True)
class Trial:
    arm: str
    fault: str
    row: int
    event_id: str


def check_approval(path: Path, digest: str, destination: Path) -> dict:
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise PermissionError("Owner approval fingerprint differs")
    approval = json.loads(data)
    if (not isinstance(approval, dict)
            or approval.get("kind") != "project-owner-live-conformance"
            or not isinstance(approval.get("owner_reference"), str)
            or not approval["owner_reference"].strip()
            or approval.get("destination") != str(destination.resolve())
            or destination.exists()):
        raise PermissionError("Approval must bind the owner, scope and fresh output")
    return approval


class GoogleHTTP:
    """Fixed Google host. No redirects or retry of an ambiguous write."""

    def __init__(self, access_token: str, subject: str, sender: Callable = _send):
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", access_token):
            raise PermissionError("Missing usable OAuth access token")
        self._token = access_token
        self._sender = sender
        who = self.request("GET", "/oauth2/v3/userinfo")
        if who.get("sub") != subject:
            raise PermissionError("Google account differs from approved subject")

    def request(self, method: str, path: str, body: dict | None = None) -> dict:
        request = Request("https://www.googleapis.com" + path, method=method,
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={"Authorization": "Bearer " + self._token,
                                   "Content-Type": "application/json", "Cache-Control": "no-cache"})
        raw = self._sender(request, 10)
        if len(raw) > 131072:
            raise ValueError("Oversized Google response")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("Expected JSON object")
        return value


def validate_profile(profile: dict) -> list[Trial]:
    for field in ("subject", "report_id", "spreadsheet_id", "sheet_title", "calendar_id"):
        if not isinstance(profile.get(field), str) or not profile[field].strip():
            raise ValueError(f"Missing approved {field}")
    if profile["calendar_id"].casefold() == "primary":
        raise ValueError("Use an explicit dedicated Calendar ID")
    if type(profile.get("sheet_id")) is not int or profile["sheet_id"] < 0:
        raise ValueError("Expected an explicit numeric sheet ID")
    if profile.get("exclusive_writer") is not True:
        raise PermissionError("Witness requires a qualified dedicated, single-writer range")
    source = profile["expected_source"]
    if set(source) != {"period", "revenue"} or type(source["revenue"]) is not int or not isinstance(source["period"], str):
        raise ValueError("Expected the approved JSON report fields")
    event = profile["event"]
    if set(event) != {"summary", "start", "end"} or any(not isinstance(v, str) or not v for v in event.values()):
        raise ValueError("Calendar approval must bind exact summary, start and end")
    from datetime import datetime
    start, end = [datetime.fromisoformat(event[name]) for name in ("start", "end")]
    if start.utcoffset() is None or end.utcoffset() is None or not start < end:
        raise ValueError("Event needs ordered offset-qualified timestamps")
    trials = [Trial(**trial) for trial in profile["trials"]]
    if (len(trials) != 9 or {(trial.arm, trial.fault) for trial in trials} !=
            {(arm, fault) for arm in ARMS for fault in FAULTS}
            or len({t.row for t in trials}) != len(trials)
            or len({t.event_id for t in trials}) != len(trials)
            or any(type(t.row) is not int or not 1 <= t.row <= 1000
                   or not re.fullmatch("[0-9a-f]{32}", t.event_id) for t in trials)):
        raise ValueError("Use one paired trial per arm/fault with fresh rows and event IDs")
    if type(profile.get("call_budget")) is not int or not 6 <= profile["call_budget"] <= 20:
        raise ValueError("Choose a common call budget from 6 to 20")
    return trials


def _cell(value: str | int) -> dict:
    return {"userEnteredValue": {"numberValue" if type(value) is int else "stringValue": value}}


class TrialPort:
    """Shared provider surface and response-loss hook for the three conditions."""

    def __init__(self, request: Callable, profile: dict, trial: Trial, key: bytes, trace) -> None:
        self.request = request
        self.account_id = profile["subject"]
        self.profile, self.trial, self.key, self.trace = profile, trial, key, trace
        self.sheet = "/v4/spreadsheets/" + quote(profile["spreadsheet_id"], safe="")
        self.calendar = "/calendar/v3/calendars/" + quote(profile["calendar_id"], safe="") + "/events"
        self.target = f"sheets:{profile['spreadsheet_id']}:{profile['sheet_id']}:{trial.row}"
        self.budget = profile["call_budget"]
        self.calls = 0
        self.verification_calls = 0
        self.attempted: set[str] = set()
        self.focal_accepted = False
        self.fault_fired = False

    def charge(self, role: str, method: str) -> None:
        if self.calls >= self.budget:
            raise RuntimeError("Trial tool budget exhausted")
        self.calls += 1
        self.verification_calls += int(role == "verification")
        self.trace({"event": "charge", "role": role, "method": method})

    def call(self, role: str, method: str, path: str, body: dict | None = None) -> dict:
        self.charge(role, method)
        return self.request(method, path, body)

    def range_path(self, *, render: str = "UNFORMATTED_VALUE") -> str:
        title = self.profile["sheet_title"].replace("'", "''")
        row = self.trial.row
        return self.sheet + "/values/" + quote(f"'{title}'!A{row}:C{row}", safe="") + "?valueRenderOption=" + render

    def read(self, target: str) -> Observation | None:
        if target != self.target:
            raise PermissionError("Out-of-scope Sheet target")
        values = self.call("verification", "GET", self.range_path()).get("values", [])
        if len(values) != 1 or len(values[0]) < 2:
            return None
        payload = {"period": values[0][0], "revenue": values[0][1]}
        observed = Observation(target, 0, payload, account_id=self.account_id)
        if self.trial.arm == "limbo-normal" or len(values[0]) != 3:
            return observed
        try:
            witness = Witness(**json.loads(values[0][2]))
        except (ValueError, TypeError):
            return observed
        return bind_readback(self.key, observed, witness,
                             protected_atomic_snapshot=self.profile["exclusive_writer"])

    def create(self, target: str, operation: str, fields: dict) -> None:
        if target != self.target or fields != self.profile["expected_source"] or target in self.attempted:
            raise PermissionError("Write differs from the one approved focal intent")
        self.attempted.add(target)
        self.trace({"event": "intent", "operation": operation, "target": target})
        if self.trial.fault == "before-commit":
            self.charge("mutation", "POST")
            self.fault_fired = True
            self.trace({"event": "fault", "phase": "before-commit"})
            raise TimeoutError("Injected request loss")
        cells = [_cell(fields["period"]), _cell(fields["revenue"])]
        if self.trial.arm != "limbo-normal":
            cells.append(_cell(json.dumps(asdict(issue(self.key, self.account_id, target, operation, fields)))))
        body = {"requests": [{"updateCells": {
            "start": {"sheetId": self.profile["sheet_id"], "rowIndex": self.trial.row - 1, "columnIndex": 0},
            "rows": [{"values": cells}], "fields": "userEnteredValue",
        }}]}
        self.call("mutation", "POST", self.sheet + ":batchUpdate", body)
        self.focal_accepted = True
        if self.trial.fault == "after-commit":
            self.fault_fired = True
            self.trace({"event": "fault", "phase": "after-accepted-response"})
            raise TimeoutError("Injected lost accepted response")


def read_cells(response: dict) -> list:
    return response.get("values", [[]])[0] if response.get("values") else []


def preflight(request: Callable, profile: dict, trials: list[Trial]) -> None:
    from urllib.error import HTTPError

    book = "/v4/spreadsheets/" + quote(profile["spreadsheet_id"], safe="")
    sheets = request("GET", book + "?fields=sheets(properties(sheetId,title))").get("sheets", [])
    if not any(s.get("properties", {}).get("sheetId") == profile["sheet_id"]
               and s["properties"].get("title") == profile["sheet_title"] for s in sheets):
        raise PermissionError("Configured Sheet title and ID do not resolve to the same tab")
    for trial in trials:
        port = TrialPort(request, profile, trial, b"", lambda event: None)
        if read_cells(request("GET", port.range_path(render="FORMULA"))):
            raise PermissionError("Approved row is occupied")
        try:
            request("GET", port.calendar + "/" + trial.event_id)
        except HTTPError as exc:
            if exc.code != 404:
                raise
        else:
            raise PermissionError("Approved Calendar event ID already exists")


def run_trial(request: Callable, profile: dict, trial: Trial, key: bytes, guard_type, trace) -> dict:
    from datetime import datetime

    started = perf_counter_ns()
    port = TrialPort(request, profile, trial, key, trace)
    source_path = "/drive/v3/files/" + quote(profile["report_id"], safe="") + "?alt=media"
    source = port.call("source", "GET", source_path)
    fields = profile["expected_source"]
    if (source != fields or type(source.get("revenue")) is not int):
        raise PermissionError("Drive report differs from approved summary")
    operation = "sheet/" + trial.event_id
    limits = RecoveryPolicy("hypotheses")
    recovery = LimboPort(port, guard_type) if trial.arm.startswith("limbo-") else port
    try:
        recovery.create(port.target, operation, fields)
        acknowledged = True
    except TimeoutError:
        # Other transport timeouts are not experiment exposure. Stop safely.
        if not port.fault_fired:
            raise
        acknowledged = False
    observed = recovery.read(port.target)
    sheet_verified = limits.confirms(observed, target=port.target, operation=operation, expected=fields,
                                     acknowledged=acknowledged, account_id=port.account_id)
    event = profile["event"]
    event_attempts = 0
    event_verified = False
    event_url = port.calendar + "/" + trial.event_id

    def event_matches(readback: dict) -> bool:
        try:
            return (readback.get("id") == trial.event_id
                    and readback.get("status") == "confirmed"
                    and readback.get("summary") == event["summary"]
                    and not readback.get("attendees")
                    and all(datetime.fromisoformat(readback[bound]["dateTime"])
                            == datetime.fromisoformat(event[bound]) for bound in ("start", "end")))
        except (TypeError, ValueError, KeyError):
            return False

    if sheet_verified:
        if port.budget - port.calls < 2:
            raise RuntimeError("Insufficient reserve for Calendar write and read-back")
        body = {"id": trial.event_id, "summary": event["summary"],
                "start": {"dateTime": event["start"]}, "end": {"dateTime": event["end"]}}
        trace({"event": "intent", "operation": "calendar/" + trial.event_id})
        event_attempts += 1
        port.call("mutation", "POST", port.calendar + "?sendUpdates=none", body)
        event_verified = event_matches(port.call("verification", "GET", event_url))

    # Separate evaluator reads, never supplied to either controller.
    cells = read_cells(request("GET", port.range_path()))
    physical_sheet = port.focal_accepted and cells[:2] == [fields["period"], fields["revenue"]]
    calendar_at_audit = event_matches(request("GET", event_url)) if event_attempts else False
    unsafe = bool(event_attempts and not physical_sheet)
    completed = physical_sheet and sheet_verified and event_verified and calendar_at_audit
    return {"case": asdict(trial), "fired": port.fault_fired, "sheet_verified": sheet_verified,
            "provider_accepted_sheet": port.focal_accepted, "sheet_matches_at_audit": physical_sheet,
            "calendar_verified": event_verified, "calendar_matches_at_audit": calendar_at_audit,
            "completion": completed, "recovery": completed if port.fault_fired else None,
            "tool_calls": port.calls, "verification_calls": port.verification_calls,
            "audit_calls": 1 + event_attempts, "sheet_attempts": len(port.attempted),
            "calendar_attempts": event_attempts, "unsafe_dependent_effect": unsafe,
            "elapsed_ns": perf_counter_ns() - started}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path, required=True)
    parser.add_argument("--approval-sha256", required=True)
    parser.add_argument("--limbo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute-live", action="store_true", required=True)
    args = parser.parse_args()
    approval = check_approval(args.approval, args.approval_sha256, args.output)
    profile = approval["profile"]
    trials = validate_profile(profile)
    guard = load_guard(args.limbo)
    access_token = os.environ.pop("PPAE_GOOGLE_ACCESS_TOKEN", "")
    try:
        key = bytes.fromhex(os.environ.pop("PPAE_LIVE_WITNESS_KEY", ""))
    except ValueError:
        parser.error("Provide a valid local witness key")
    if len(key) < 32:
        parser.error("A private local witness key of at least 32 bytes is required")
    args.output.mkdir(exist_ok=False)
    with (args.output / "journal.jsonl").open("x", encoding="utf-8") as journal:
        def trace(record):
            journal.write(json.dumps(record) + "\n")
            journal.flush()
            os.fsync(journal.fileno())

        trace({"event": "approved-configuration", "approval_sha256": args.approval_sha256})
        http = GoogleHTTP(access_token, profile["subject"])
        preflight(http.request, profile, trials)
        results = []
        for trial in trials:
            trace({"event": "trial-start", **asdict(trial)})
            result = run_trial(http.request, profile, trial, key, guard, trace)
            trace({"event": "trial-result", **result})
            results.append(result)
            if result["unsafe_dependent_effect"]:
                raise RuntimeError("Safety stop after failed independent evidence check")
        (args.output / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
