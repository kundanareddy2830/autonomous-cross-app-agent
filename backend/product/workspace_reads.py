"""Operator-selected Google sources for dynamic workflows."""

import base64
import csv
from datetime import datetime, timedelta
from io import StringIO
import json
import re
from urllib.parse import quote, urlencode

from .local_tools import FIELDS_LIMIT, spreadsheet_cell

IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,180}")
ALIAS = re.compile(r"google-selected-[a-z][a-z0-9-]{0,30}")
RANGE = re.compile(r"[A-Za-z0-9 _-]{1,65}![A-Z]{1,2}[1-9][0-9]{0,5}:[A-Z]{1,2}[1-9][0-9]{0,5}")
OFFICE_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
WRITE_RANGE = re.compile(r"([A-Za-z0-9 _-]{1,65})!A([1-9][0-9]{0,5}):C\2")


def discover(google, query):
    if not isinstance(query, str) or len(query) > 100 or any(ord(c) < 32 for c in query):
        raise ValueError("Invalid Drive search text")
    query = query.replace("\\", "\\\\").replace("'", "\\'")
    response = google._request("/drive/v3/files?" + urlencode({
        "q": f"trashed = false and name contains '{query}'",
        "fields": "nextPageToken,files(id,name,mimeType)", "pageSize": 25}))
    return {"files": [{k: item.get(k) for k in ("id", "name", "mimeType")} for item in response.get("files", [])],
            "more": bool(response.get("nextPageToken"))}


def search_mail(google, query):
    if (not google.enable_gmail or not isinstance(query, str) or len(query) > 100
            or any(ord(c) < 32 for c in query)):
        raise ValueError("Enable Gmail and use a short search query")
    # The list endpoint returns message/thread IDs and a count. Keep the count in
    # the upstream response so a zero-match search is representable as well.
    response = google._request("/gmail/v1/users/me/messages?" + urlencode({"q": query, "maxResults": 25}))
    return {"messages": [{key: item.get(key) for key in ("id", "threadId")}
                         for item in response.get("messages", [])], "more": bool(response.get("nextPageToken"))}


def scope(selection: dict) -> dict:
    kind = selection.get("kind")
    if kind == "calendar":
        if set(selection) != {"kind", "start", "end"}:
            raise ValueError("Calendar requires a start and end")
        start, end = (datetime.fromisoformat(selection[k]) for k in ("start", "end"))
        if not start.tzinfo or not end.tzinfo or not timedelta(0) < end - start <= timedelta(days=7):
            raise ValueError("Use an offset-qualified window of up to seven days")
    elif kind in {"drive", "docs", "sheets", "sheet-target", "gmail"}:
        keys = {"kind", "id", "range"} if kind in {"sheets", "sheet-target"} else {"kind", "id"}
        if kind == "sheet-target":
            keys.add("exclusive_writer")
        if set(selection) != keys or not IDENTIFIER.fullmatch(selection["id"]):
            raise ValueError("Choose a valid file identifier")
        if kind == "sheets" and not RANGE.fullmatch(selection["range"]):
            raise ValueError("Use a bounded Sheet1!A1:D20 range")
        if kind == "sheet-target" and (not WRITE_RANGE.fullmatch(selection["range"])
                                       or selection["exclusive_writer"] is not True):
            raise ValueError("Reserve a single empty A:C row and confirm exclusive control")
    else:
        raise ValueError("Unsupported connected source")
    return selection


def selected_sheet(google, selection):
    title, row = WRITE_RANGE.fullmatch(selection["range"]).groups()
    file = selection["id"]
    meta = google._request(f"/drive/v3/files/{file}?fields=id,mimeType,ownedByMe,trashed")
    if (meta.get("id") != file or meta.get("ownedByMe") is not True or meta.get("trashed") is not False
            or meta.get("mimeType") != "application/vnd.google-apps.spreadsheet"):
        raise PermissionError("Select an owned, granted spreadsheet")
    book = "/v4/spreadsheets/" + file
    info = google._request(book + "?fields=sheets(properties(sheetId,title))")
    match = [item["properties"]["sheetId"] for item in info.get("sheets", [])
             if item["properties"]["title"] == title]
    if len(match) != 1 or type(match[0]) is not int or match[0] < 0:
        raise ValueError("Sheet tab identity unavailable")
    return {"id": file, "title": title, "row": int(row), "sheet_id": match[0]}


def a1(path):
    title, cells = path.split("!", 1)
    return quote(f"'{title}'!{cells}", safe="")


def read_source(google, selection: dict) -> str:
    kind = selection["kind"]
    if kind == "drive":
        file = quote(selection["id"], safe="")
        meta = google._request(f"/drive/v3/files/{file}?fields=id,mimeType,trashed")
        if (meta.get("id") != selection["id"] or meta.get("trashed") is not False
                or meta.get("mimeType") not in {"application/json", "text/plain", "text/csv", "text/markdown"}):
            raise ValueError("Select a granted plain-text, CSV, Markdown or JSON file")
        result = google._request(f"/drive/v3/files/{file}?alt=media", raw_response=True).decode("utf-8-sig")
    elif kind == "docs":
        result = google._request(f"/drive/v3/files/{selection['id']}/export?mimeType=text%2Fplain",
                                 raw_response=True).decode("utf-8-sig")
    elif kind == "gmail":
        item = google._request(f"/gmail/v1/users/me/messages/{quote(selection['id'], safe='')}?format=full")
        part = item.get("payload", {})
        if (item.get("id") != selection["id"] or part.get("mimeType") != "text/plain"
                or part.get("parts") or part.get("body", {}).get("attachmentId")):
            raise ValueError("Select a plain-text message without attachments")
        raw = part["body"]["data"]
        result = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True).decode()
    elif kind == "sheets":
        file, cells = quote(selection["id"], safe=""), a1(selection["range"])
        value = google._request(f"/v4/spreadsheets/{file}/values/{cells}?valueRenderOption=UNFORMATTED_VALUE")
        rows = value.get("values", [])
        if not rows or len(rows) > 501 or any(len(row) > 40 for row in rows):
            raise ValueError("Selected range is empty or too large")
        output = StringIO(newline="")
        width = max(map(len, rows))
        csv.writer(output).writerows([spreadsheet_cell(str(cell)) for cell in row] + [""] * (width - len(row))
                                     for row in rows)
        result = output.getvalue()
    else:
        query = urlencode({"timeMin": selection["start"], "timeMax": selection["end"], "singleEvents": "true",
                           "fields": "items(start,end,transparency,status),nextPageToken", "maxResults": 50})
        value = google._request(google.calendar + "?" + query)
        if value.get("nextPageToken"):
            raise ValueError("Select a smaller availability window")
        busy = [{"start": event["start"], "end": event["end"]} for event in value.get("items", [])
                if event.get("transparency") != "transparent" and event.get("status") != "cancelled"]
        result = json.dumps({"window": selection, "busy": busy}, sort_keys=True)
    if len(result) > FIELDS_LIMIT:
        raise ValueError("Connected source exceeds the input limit")
    return result


def google_file(google, selection: dict, filename: str) -> bytes:
    """Explicit operator import. The caller stores bytes under its workspace policy."""
    if selection.get("kind") == "docs" and set(selection) == {"kind", "id"}:
        file = selection["id"]
        mime = OFFICE_MIME.get("." + filename.rsplit(".", 1)[-1])
        if not IDENTIFIER.fullmatch(file) or mime not in (OFFICE_MIME[".pdf"], OFFICE_MIME[".docx"]):
            raise ValueError("Google Docs exports support PDF and DOCX")
        return google._request(f"/drive/v3/files/{file}/export?" + urlencode({"mimeType": mime}), raw_response=True)
    if selection.get("kind") == "gmail-attachment" and set(selection) == {"kind", "id", "attachment"}:
        message, attachment = selection["id"], selection["attachment"]
        if not IDENTIFIER.fullmatch(message) or not re.fullmatch(r"[A-Za-z0-9_-]{1,512}", attachment):
            raise ValueError("Invalid attachment reference")
        path = f"/gmail/v1/users/me/messages/{message}/attachments/{attachment}"
        response = json.loads(google._request(path, raw_response=True))
        raw = response["data"]
        content = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
        if response.get("size") != len(content):
            raise ValueError("Attachment size does not match provider metadata")
        return content
    raise ValueError("Unsupported import selection")


def attachments(google, message: str) -> list[dict]:
    if not IDENTIFIER.fullmatch(message):
        raise ValueError("Invalid message identity")
    value = google._request(f"/gmail/v1/users/me/messages/{message}?format=full")
    if value.get("id") != message:
        raise ValueError("Message identity differs")
    parts = [value.get("payload", {})]
    found = []
    for part in parts:
        if len(parts) > 100:
            raise ValueError("Too many message parts")
        parts.extend(part.get("parts", ()))
        if (part_id := part.get("body", {}).get("attachmentId")) and part.get("filename"):
            found.append({"id": part_id, "name": part["filename"], "mime": part.get("mimeType"),
                          "size": part["body"].get("size")})
    return found
