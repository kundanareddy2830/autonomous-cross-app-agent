"""Durable product path for the bounded Google capability profile."""

from dataclasses import asdict
import sqlite3
from uuid import uuid4

from .plans import model_plan, plan
from .runtime import Runtime, encode


class GoogleRuntime(Runtime):
    def __init__(self, path, provider, *, propose=None):
        super().__init__(path, provider, propose=propose)
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS google_intents (target TEXT PRIMARY KEY, run TEXT, operation TEXT, payload TEXT)")

    def _load(self, run_id):
        run = super()._load(run_id)
        if run["provider_binding"] != self.provider.binding:
            raise PermissionError("Resource profile or witness key differs. Restore the original setup before resuming.")
        return run

    def _payload_for(self, step, source):
        if step["app"] == "sheets":
            return {key: source.fields[key] for key in step["fields"]}
        config = self.provider.config
        return {"summary": "Report review: " + source.fields["period"], "start": config.start, "end": config.end}

    def preview(self, goal, *, budget=40):
        route = plan(goal) if self.propose is None else model_plan(goal, self.propose)
        if any(s.app not in {"sheets", "calendar"} for s in route):
            raise ValueError("Google mode supports Sheets and Calendar only")
        if not 1 <= budget <= 100 or self.provider.config.exclusive_writer is not True:
            raise PermissionError("A qualified exclusive-writer profile and valid budget are required")
        steps = [{"id": s.app, "app": s.app, "fields": list(s.fields),
                  "sources": {"drive:quarterly": list(s.fields)},
                  "needs": ["sheets"] if s.app == "calendar" and len(route) == 2
                  and "independent calendar" not in goal.lower() else [], "status": "pending",
                  "target": self.provider.sheet_target if s.app == "sheets" else self.provider.calendar_target}
                 for s in route]
        run = {"id": uuid4().hex, "goal": goal, "mode": "google", "remaining": budget,
               "account_id": self.provider.account_id, "approved": None,
               "provider_binding": self.provider.binding, "steps": steps, "policy": asdict(self.policy),
               "planner": "model-catalog" if self.propose else "offline-catalog"}
        source = self._read(run, "drive:quarterly")
        if source is None:
            raise ValueError("Approved source is unavailable")
        run["proposed"] = {s["target"]: self._payload_for(s, source) for s in steps}
        run["preview_source"] = {field: source.fields[field] for s in steps for field in s["fields"]}
        self._save(run, "write-preview")
        return self.get(run["id"])

    def approve(self, run_id, writes):
        run = self._load(run_id)
        if not self.provider.connected:
            raise PermissionError("Connect the designated Google account")
        if encode(writes) != encode(run.get("proposed")):
            raise ValueError("Approval must match every displayed Google write")
        run["approved"] = writes
        self._save(run, "exact-google-write-grant", writes=writes)
        return self.get(run_id)

    def _claim(self, run, step, operation, payload):
        target = step["target"]
        step.update(dispatched=True, status="uncertain", operation=operation)
        run["remaining"] -= 1
        try:
            with self._db() as db:
                db.execute("INSERT INTO google_intents VALUES (?, ?, ?, ?)",
                           (target, run["id"], operation, encode(payload)))
                db.execute("UPDATE runs SET snapshot=? WHERE id=?", (encode(run), run["id"]))
                db.execute("INSERT INTO events(run, detail) VALUES (?, ?)", (
                    run["id"], encode({"event": "charged", "role": "mutation", "target": target,
                                       "operation": operation, "payload": payload})))
        except sqlite3.IntegrityError:
            step.pop("dispatched")
            step.pop("operation")
            step["status"] = "blocked"
            run["remaining"] += 1
            self._save(run, "needs-intervention", target=target, reason="Target already has a durable intent")
            return False
        return True

    def _reserved_read(self, run, target):
        self._charge(run, "verification", target)
        return self.provider.empty(target)

    def advance(self, run_id, *, interrupt=False):
        run = self._load(run_id)
        if run["approved"] is None or not self.provider.connected:
            raise PermissionError("Connect and approve the exact Google writes first")
        self.provider.check_destinations()
        verified = set()
        for step in run["steps"]:
            target, task = step["target"], step["id"]
            operation = f"{run_id}/{task}"
            if not set(step["needs"]) <= verified:
                step["status"] = "blocked"
                continue
            if run["remaining"] < (2 if step.get("dispatched") else 4):
                step["status"] = "budget-blocked"
                continue
            source = self._read(run, "drive:quarterly")
            if source is None:
                step["status"] = "source-unverified"
                continue
            expected = self._payload_for(step, source)
            if (expected != run["approved"][target]
                    or any(source.fields.get(field) != run["preview_source"][field] for field in step["fields"])):
                step["status"] = "approval-stale"
                continue
            # Before a dependent mutation, refresh the upstream output and its source scope.
            if step["needs"]:
                if run["remaining"] < (2 if step.get("dispatched") else 4):
                    step["status"] = "budget-blocked"
                    continue
                parent = next(s for s in run["steps"] if s["id"] == "sheets")
                upstream = self._read(run, parent["target"])
                if (any(source.fields.get(k) != run["preview_source"][k] for k in parent["fields"])
                        or not self._confirmed(parent, upstream, run["approved"][parent["target"]], f"{run_id}/sheets")):
                    parent["status"] = "uncertain"
                    step["status"] = "blocked"
                    continue
            previously_unknown = step.get("dispatched") and not step.get("acknowledged")
            if not step.get("dispatched"):
                if not self._reserved_read(run, target):
                    step["status"] = "blocked"
                    self._save(run, "needs-intervention", target=target, reason="Reserved target is occupied")
                    continue
                if not self._claim(run, step, operation, expected):
                    continue
                try:
                    self.provider.create(target, operation, expected)
                except (ConnectionError, PermissionError, FileNotFoundError):
                    self._save(run, "provider-outcome-unknown", target=target, operation=operation)
                    break
                if interrupt:
                    self._save(run, "paused-after-dispatch", target=target)
                    break
                step["acknowledged"] = True
                self._save(run, "provider-acknowledgment", target=target, operation=operation)
            observed = self._read(run, target)
            if self._confirmed(step, observed, expected, operation):
                step["status"] = "verified"
                step["recovered"] = bool(step.get("recovered") or previously_unknown)
                verified.add(task)
                self._save(run, "verified", target=target, operation=operation,
                           source_revision=source.revision, source_fields=step["fields"],
                           recovered=step["recovered"])
            else:
                step["status"] = "uncertain"
                self._save(run, "needs-intervention", target=target, reason="Independent evidence is insufficient")
        self._save(run, "advance-finished")
        return self.get(run_id)

    def _confirmed(self, step, observed, expected, operation):
        if step["app"] == "sheets" and (observed is None or observed.operation != operation):
            return False
        return self.policy.confirms(observed, target=step["target"], operation=operation,
                                    expected=expected, acknowledged=step.get("acknowledged", False),
                                    account_id=self.provider.account_id)
