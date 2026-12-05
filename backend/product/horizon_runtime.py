"""Stage-approved DAG execution over the existing simulated provider and evidence policy."""

from dataclasses import asdict
import sqlite3
from uuid import uuid4

from .horizon_catalog import CATALOG, choose, graph_metrics, validate
from .runtime import Runtime, encode


class HorizonRuntime(Runtime):
    def __init__(self, path, provider):
        if provider.mode != "simulated":
            raise PermissionError("Long-horizon mode requires the offline provider")
        super().__init__(path, provider)
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS horizon_intents (target TEXT PRIMARY KEY, run TEXT, operation TEXT, payload TEXT)")

    def preview(self, goal, *, budget=400):
        if not 1 <= budget <= 400:
            raise ValueError("Expected a bounded tool-call budget")
        family = choose(goal)
        tasks = validate(CATALOG[family])
        run_id = uuid4().hex
        pending = [{"id": t.id, "app": t.app, "label": t.label, "bindings": t.bindings,
                    "fields": sorted(t.bindings), "needs": t.needs, "target": f"{t.app}:{run_id}/{t.id}",
                    "status": "pending"} for t in tasks]
        run = {"id": run_id, "mode": self.provider.mode, "remaining": budget, "approved": None, "proposed": {},
               "policy": asdict(self.policy), "planner": "horizon-catalog", "account_id": self.provider.account_id,
               "family": family, "graph": graph_metrics(tasks), "steps": pending}
        self._save(run, "plan-preview")
        return self._pass(run, dispatch=False)

    def approve(self, run_id, writes):
        run = self._load(run_id)
        if not run["proposed"] or encode(writes) != encode(run["proposed"]):
            raise ValueError("Approval must match the full displayed stage")
        approved = run["approved"] or {}
        approved.update(writes)
        run.update(approved=approved, proposed={})
        self._save(run, "exact-simulated-write-grant", writes=writes)
        return self.get(run_id)

    def advance(self, run_id, *, interrupt=False):
        run = self._load(run_id)
        if run["approved"] is None:
            raise PermissionError("Approve the first stage before execution")
        return self._pass(run, dispatch=True, interrupt=interrupt)

    def _claim(self, run, step, operation, payload):
        """Commit immutable intent, debit and run state before provider dispatch."""
        step.update(dispatched=True, status="uncertain")
        run["remaining"] -= 1
        try:
            with self._db() as db:
                db.execute("INSERT INTO horizon_intents VALUES (?, ?, ?, ?)",
                           (step["target"], run["id"], operation, encode(payload)))
                db.execute("UPDATE runs SET snapshot=? WHERE id=?", (encode(run), run["id"]))
                db.execute("INSERT INTO events(run, detail) VALUES (?, ?)",
                           (run["id"], encode({"event": "charged", "role": "mutation",
                                               "target": step["target"], "operation": operation})))
        except sqlite3.IntegrityError:
            step["dispatched"] = False
            step["status"] = "blocked"
            run["remaining"] += 1
            self._save(run, "needs-intervention", target=step["target"], reason="Target already has a durable intent")
            return False
        return True

    def _observe(self, run, target):
        if run["remaining"] < 1:
            return None
        try:
            return self._read(run, target)
        except (ConnectionError, TimeoutError, FileNotFoundError):
            return None

    def _pass(self, run, *, dispatch, interrupt=False):
        # One bounded observation view per pass. A new pass never reuses stale read-back.
        sources, verified_fields = {}, {}
        run["proposed"] = {}
        approved = run["approved"] or {}
        previous = {step["id"] for step in run["steps"] if step["status"] == "verified"}
        for step in run["steps"]:
            # Historical decisions remain in the timeline. Reuse needs current evidence.
            step["preserved"] = False
            step["status"] = "pending"
        self._save(run, "revalidation-started")
        for step in run["steps"]:
            target = step["target"]
            operation = f'{run["id"]}/{step["id"]}'
            before = run["remaining"]
            fresh = {"label": step["label"]}
            for output, (origin, field) in step["bindings"].items():
                if origin.startswith("drive:"):
                    if origin not in sources:
                        sources[origin] = self._observe(run, origin)
                    values = sources[origin].fields if sources[origin] is not None else {}
                else:
                    values = verified_fields.get(origin, {})
                if field in values:
                    fresh[output] = values[field]
            complete_inputs = len(fresh) == len(step["bindings"]) + 1
            authorized = approved.get(target)
            was_unacknowledged = step.get("dispatched") and not step.get("acknowledged")
            if not step.get("dispatched"):
                if not complete_inputs:
                    step["status"] = ("budget-blocked" if not run["remaining"] else
                                      "blocked" if step["needs"] else "source-unverified")
                    continue
                if run["remaining"] < 2:
                    step["status"] = "budget-blocked"
                    continue
                if fresh != authorized:
                    run["proposed"][target] = fresh
                    step["status"] = "needs-approval"
                    continue
                if not dispatch:
                    continue
                if not self._claim(run, step, operation, fresh):
                    continue
                try:
                    self.provider.create(target, operation, fresh)
                except (TimeoutError, ConnectionError):
                    self._save(run, "provider-outcome-unknown", target=target)
                    continue
                if interrupt:
                    self._save(run, "paused-after-dispatch", target=target)
                    break
                step["acknowledged"] = True
                self._save(run, "provider-acknowledgment", target=target)
            observed = self._observe(run, target)
            verified = (authorized is not None and self.policy.confirms(
                observed, target=target, operation=operation, expected=authorized,
                acknowledged=step.get("acknowledged", False), account_id=self.provider.account_id
            ))
            # Sheets uses the witness, and the other offline adapters expose native operation IDs.
            if observed is None or observed.operation != operation:
                verified = False
            if not verified:
                step["status"] = "budget-blocked" if before == 0 else "uncertain"
                self._save(run, "needs-intervention", target=target, reason="Independent evidence is insufficient")
                continue
            assert observed is not None and authorized is not None
            scoped = {field: observed.fields[field] for field, value in fresh.items()
                      if field != "label" and authorized.get(field) == value}
            verified_fields[step["id"]] = scoped
            if complete_inputs and fresh == authorized:
                step["status"] = "verified"
                step["preserved"] = step["id"] in previous
                step["recovered"] = bool(step.get("recovered") or was_unacknowledged)
                self._save(run, "verified", target=target, operation=operation, fields=sorted(scoped),
                           preserved=step["preserved"], recovered=step["recovered"])
            else:
                step["status"] = "approval-stale" if complete_inputs else "blocked"
                self._save(run, "scope-revalidated", target=target, fields=sorted(scoped))
        self._save(run, "advance-finished")
        return self.get(run["id"])
