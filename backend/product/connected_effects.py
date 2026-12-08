"""Create-once operations confined to the existing Google resource profile."""

from contextlib import closing
import json
import sqlite3
from pathlib import Path

from .google_live import GoogleProvider
from .provider import Fields

REMOTE = {"write-google-sheet": 2, "insert-google-event": 1}


class ConnectedEffects:
    def __init__(self, ledger: Path, google: GoogleProvider):
        self.google = google
        self.ledger = ledger
        with closing(sqlite3.connect(ledger)) as db, db:
            # Share physical-target exclusion with the original Google runtime.
            db.execute("CREATE TABLE IF NOT EXISTS google_intents "
                       "(target TEXT PRIMARY KEY, run TEXT, operation TEXT, payload TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS dynamic_effects "
                       "(logical TEXT PRIMARY KEY, operation TEXT UNIQUE, recipe TEXT, ack INTEGER)")

    def describe(self, tool: str, fields: Fields) -> dict:
        cfg = self.google.config
        if tool == "write-google-sheet":
            period, revenue = fields["input_1"], fields["input_2"]
            if not isinstance(period, str) or not 1 <= len(period) <= 80 or type(revenue) is not int or abs(revenue) >= 2**53:
                raise ValueError("Sheets requires a short period and an exact integer revenue")
            return {"target": self.google.sheet_target, "range": f"{cfg.sheet_title}!A{cfg.row}:C{cfg.row}",
                    "payload": {"period": period, "revenue": revenue}, "evidence": "atomic operation witness in column C"}
        summary = fields["input_1"]
        if tool != "insert-google-event" or not isinstance(summary, str) or not 1 <= len(summary.strip()) <= 240:
            raise ValueError("Calendar requires a summary of 1 to 240 characters")
        return {"target": self.google.calendar_target, "payload": {"summary": summary, "start": cfg.start,
                "end": cfg.end}, "attendees": [], "sendUpdates": "none"}

    def create(self, logical: str, operation: str, recipe: Fields):
        if not self.google.connected or self.google.config.exclusive_writer is not True:
            raise PermissionError("Connect the qualified Google profile")
        action = self.describe(logical.partition(":")[0], recipe)
        self.google.check_destinations()
        if not self.google.empty(action["target"]):
            raise PermissionError("Reserved destination is occupied")
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("INSERT INTO google_intents VALUES (?,?,?,?)", (action["target"], operation.split("/")[0],
                       operation, json.dumps(action["payload"], sort_keys=True)))
            db.execute("INSERT INTO dynamic_effects VALUES (?,?,?,0)", (logical, operation, json.dumps(recipe)))
        self.google.create(action["target"], operation, action["payload"])
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("UPDATE dynamic_effects SET ack=1 WHERE logical=?", (logical,))

    def read(self, logical: str):
        with closing(sqlite3.connect(self.ledger)) as db:
            row = db.execute("SELECT d.operation,d.recipe,d.ack,i.target,i.payload FROM dynamic_effects d "
                             "JOIN google_intents i ON i.operation=d.operation WHERE logical=?", (logical,)).fetchone()
        if row is None:
            return None
        operation, recipe_json, acknowledged, target, payload_json = row
        recipe = json.loads(recipe_json)
        tool = logical.partition(":")[0]
        expected = self.describe(tool, recipe)
        if target != expected["target"] or json.loads(payload_json) != expected["payload"]:
            return None
        observed = self.google.read(target)
        if (not observed or not observed.fresh or observed.account_id != self.google.account_id
                or observed.target != target or observed.fields != expected["payload"]):
            return None
        if tool == "write-google-sheet":
            if observed.operation != operation or not observed.marker_eligible:
                return None
        elif not acknowledged:
            return None
        return recipe, operation, json.dumps(observed.fields, sort_keys=True)
