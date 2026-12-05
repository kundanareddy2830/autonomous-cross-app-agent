"""Offline browser demo of the real Google runtime using a local provider fixture."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit

from backend.product.google_live import GoogleProvider, GoogleTarget
from backend.product.server import serve


TARGET = GoogleTarget(
    subject="synthetic-subject", email="synthetic@example.test", project_id="offline-demo",
    report_id="mock-report", spreadsheet_id="mock-workbook", sheet_id=0, sheet_title="Mock Summary",
    row=2, calendar_id="synthetic@group.calendar.google.com", event_id="1" * 32,
    start="2030-12-15T10:00:00+05:30", end="2030-12-15T10:15:00+05:30", exclusive_writer=True,
)


class MockGoogle:
    """Persist the provider's separate synthetic state across application processes."""

    def __init__(self, path: Path):
        self.path = path

    def send(self, request, timeout):
        state = json.loads(self.path.read_bytes()) if self.path.exists() else {"row": [], "event": None, "posts": []}
        url = urlsplit(request.full_url)
        path = unquote(url.path)
        method = request.get_method()
        if method == "POST":
            body = json.loads(request.data)
            if path == "/v4/spreadsheets/mock-workbook:batchUpdate" and url.netloc == "sheets.googleapis.com":
                update, = body["requests"]
                row, = update["updateCells"]["rows"]
                assert not state["row"] and update["updateCells"]["start"] == {"sheetId": 0, "rowIndex": 1, "columnIndex": 0}
                state["row"] = [next(iter(cell["userEnteredValue"].values())) for cell in row["values"]]
                state["posts"].append("sheets")
            elif path == f"/calendar/v3/calendars/{TARGET.calendar_id}/events" and url.query == "sendUpdates=none":
                assert state["event"] is None and "attendees" not in body and body["id"] == TARGET.event_id
                state["event"] = dict(body, status="confirmed")
                state["posts"].append("calendar")
            else:
                raise AssertionError("Unexpected mock mutation")
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(state), encoding="utf-8")
            temp.replace(self.path)
            return b"{}"
        if path == "/v1/userinfo":
            data = {"sub": TARGET.subject, "email": TARGET.email, "email_verified": True}
        elif path == "/drive/v3/files/mock-report" and url.query == "alt=media":
            data = {"period": "Q4", "revenue": 42}
        elif path in ("/drive/v3/files/mock-report", "/drive/v3/files/mock-workbook"):
            data = {"id": path.rsplit("/", 1)[-1], "ownedByMe": True, "trashed": False}
        elif path == "/v4/spreadsheets/mock-workbook":
            data = {"sheets": [{"properties": {"sheetId": TARGET.sheet_id, "title": TARGET.sheet_title}}]}
        elif path == "/v4/spreadsheets/mock-workbook/values/'Mock Summary'!A2:C2":
            data = {"values": [state["row"]]} if state["row"] else {}
        elif path == f"/calendar/v3/calendars/{TARGET.calendar_id}/events":
            data = {"accessRole": "owner"}
        elif path == f"/calendar/v3/calendars/{TARGET.calendar_id}/events/{TARGET.event_id}":
            if state["event"] is None:
                raise HTTPError(request.full_url, 404, "absent", {}, None)
            data = state["event"]
        else:
            raise AssertionError("Unexpected mock read")
        return json.dumps(data).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("results/google-product-mock"))
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    args.data.mkdir(parents=True, exist_ok=True)
    provider = GoogleProvider(TARGET, b"synthetic fixture key only v1!!!",
                              sender=MockGoogle(args.data / "mock-provider.json").send)
    provider.accept_token("synthetic-token")
    serve(args.data, args.port, google=provider, mock_demo=True)


if __name__ == "__main__":
    main()
