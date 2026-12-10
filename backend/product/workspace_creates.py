"""Approved create-only operations with acknowledged identity and read-back."""

import base64
from dataclasses import asdict
from datetime import datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from hashlib import sha256
import json
import re
from urllib.parse import quote, urlencode

from .workspace_reads import IDENTIFIER, a1
from .commit_witness import Witness, bind_readback, issue
from .provider import Observation

CREATE = {"upload-drive-text": 2, "create-gmail-draft": 3, "create-calendar-event": 3}
SELECTED_SHEET = "write-selected-sheet"


def sheet_description(recipe):
    dest = json.loads(recipe["input_1"])
    label, value = recipe["input_2"], recipe["input_3"]
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 240 or type(value) is not int or abs(value) >= 2**53:
        raise ValueError("Selected rows require a short label and exact integer")
    return {"target": f"sheets:{dest['id']}:{dest['sheet_id']}:{dest['row']}",
            "destination": dest, "range": f"{dest['title']}!A{dest['row']}:C{dest['row']}",
            "payload": {"label": label, "value": value}, "evidence": "atomic operation witness in column C"}


def sheet_request(google, action, operation, *, dispatch=False):
    dest = action["destination"]
    path = f"/v4/spreadsheets/{dest['id']}"
    values_path = path + "/values/" + a1(action["range"])
    expected = action["payload"]
    if dispatch:
        if any(google._request(values_path + "?valueRenderOption=FORMULA").get("values", [])):
            raise PermissionError("Selected row is occupied")
        witness = issue(google._key, google.account_id, action["target"], operation, expected)
        google._request(path + ":batchUpdate", {"requests": [{"updateCells": {
            "start": {"sheetId": dest["sheet_id"], "rowIndex": dest["row"] - 1, "columnIndex": 0},
            "rows": [{"values": [{"userEnteredValue": {"stringValue": expected["label"]}},
                                {"userEnteredValue": {"numberValue": expected["value"]}},
                                {"userEnteredValue": {"stringValue": json.dumps(asdict(witness))}}]}],
            "fields": "userEnteredValue"}}]})
        return True
    rows = google._request(values_path + "?valueRenderOption=UNFORMATTED_VALUE").get("values", [])
    if len(rows) != 1 or len(rows[0]) != 3:
        return False
    label, value, marker = rows[0]
    obs = Observation(action["target"], 0, {"label": label, "value": value}, account_id=google.account_id)
    verified = bind_readback(google._key, obs, Witness(**json.loads(marker)), protected_atomic_snapshot=True)
    return verified.fields == expected and verified.operation == operation and verified.marker_eligible


def description(tool, recipe, logical, google):
    values = [recipe[f"input_{i}"] for i in range(1, CREATE[tool] + 1)]
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError("The selected action needs nonempty text arguments")
    if tool == "upload-drive-text":
        name, content = values
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,90}\.txt", name) or len(content) > 10000:
            raise ValueError("Use a .txt name and at most 10000 characters")
        payload = {"name": name, "content": content}
    elif tool == "create-gmail-draft":
        recipient, subject, body = values
        if (not google.enable_gmail or not re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", recipient)
                or len(subject) > 160 or any(ord(char) < 32 for char in subject) or len(body) > 10000):
            raise ValueError("Use Gmail consent, one recipient, a short subject, and a bounded body")
        payload = {"to": recipient, "subject": subject, "body": body.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")}
    else:
        summary, start, end = values
        limits = datetime.fromisoformat(start), datetime.fromisoformat(end)
        if (len(summary) > 240 or not all(value.utcoffset() is not None for value in limits)
                or not timedelta(0) < limits[1] - limits[0] <= timedelta(days=1)):
            raise ValueError("Use a short title and an offset-qualified event window of up to one day")
        payload = {"summary": summary, "start": start, "end": end,
                   "id": sha256(logical.encode()).hexdigest()[:32], "sendUpdates": "none", "attendees": []}
    destination = (f"calendar:{google.config.calendar_id}:{payload['id']}" if tool == "create-calendar-event"
                   else f"{tool}:{logical}")
    return {"target": destination, "payload": payload, "evidence": "acknowledged identity and independent read-back"}


def create(google, tool, payload, operation):
    if tool == "upload-drive-text":
        boundary = "ppae_" + sha256(operation.encode()).hexdigest()
        check = payload["content"].encode()
        if boundary.encode() in check:
            raise ValueError("Upload contains reserved multipart delimiter")
        metadata = json.dumps({"name": payload["name"], "mimeType": "text/plain"})
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadata}\r\n"
                f"--{boundary}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n").encode()
        body += check + f"\r\n--{boundary}--\r\n".encode()
        reply = google._request("/upload/drive/v3/files?uploadType=multipart&fields=id", body,
                                content_type=f"multipart/related; boundary={boundary}")
    elif tool == "create-gmail-draft":
        message = EmailMessage(policy=policy.SMTP)
        message["To"], message["Subject"] = payload["to"], payload["subject"]
        message.set_content(payload["body"], cte="base64")
        encoded = base64.urlsafe_b64encode(message.as_bytes()).decode()
        reply = google._request("/gmail/v1/users/me/drafts", {"message": {"raw": encoded}})
    else:
        window = urlencode({"timeMin": payload["start"], "timeMax": payload["end"], "singleEvents": "true",
                            "fields": "items(id,transparency,status),nextPageToken", "maxResults": 50})
        available = google._request(google.calendar + "?" + window)
        if available.get("nextPageToken") or any(e.get("transparency") != "transparent"
                                                and e.get("status") != "cancelled"
                                                for e in available.get("items", [])):
            raise PermissionError("Calendar window is occupied or availability is incomplete")
        reply = google._request(google.calendar + "?sendUpdates=none", {
            "id": payload["id"], "summary": payload["summary"],
            **{key: {"dateTime": payload[key]} for key in ("start", "end")}})
    identifier = reply.get("id")
    if not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier):
        raise ConnectionError("Provider did not acknowledge a usable object identity")
    return identifier


def matches(google, tool, identifier, payload):
    encoded = quote(identifier, safe="")
    if tool == "upload-drive-text":
        path = f"/drive/v3/files/{encoded}"
        meta = google._request(path + "?fields=id,name,mimeType,trashed")
        return (meta == {"id": identifier, "name": payload["name"], "mimeType": "text/plain", "trashed": False}
                and google._request(path + "?alt=media", raw_response=True) == payload["content"].encode())
    if tool == "create-gmail-draft":
        reply = google._request(f"/gmail/v1/users/me/drafts/{encoded}?format=raw")
        if reply.get("id") != identifier:
            return False
        raw = reply["message"]["raw"]
        message = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        return (str(message["To"]) == payload["to"] and str(message["Subject"]) == payload["subject"]
                and not any(message[field] is not None for field in ("Cc", "Bcc"))
                and not message.is_multipart() and message.get_content_type() == "text/plain"
                and message.get_content().replace("\r\n", "\n").rstrip("\n") == payload["body"])
    event = google._request(google.calendar + "/" + encoded)
    return (identifier == payload["id"] == event.get("id") and event.get("status") == "confirmed"
            and not event.get("attendees") and event.get("summary") == payload["summary"]
            and all(datetime.fromisoformat(event[key]["dateTime"]) == datetime.fromisoformat(payload[key])
                    for key in ("start", "end")))
