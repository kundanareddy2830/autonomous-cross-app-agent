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
        family = choose(goal)
        return self._preview_tasks(family, validate(CATALOG[family]), budget)

    def _preview_tasks(self, family, tasks, budget):
        """Start a trusted, already validated task catalog."""
        if not 1 <= budget <= 400:
            raise ValueError("Expected a bounded tool-call budget")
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
        if any(s.get("dispatched") and s["target"] in writes for s in run["steps"]):
            raise PermissionError("A dispatched target cannot be approved again")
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

    def _load(self, run_id):
        run = super()._load(run_id)
        approved = run["approved"] or {}
        attempted = [s for s in run["steps"] if s.get("dispatched")]
        if any(s["target"] not in approved for s in attempted):
            raise PermissionError("An attempted task has no original approved payload")
        expected = {(s["target"], f'{run_id}/{s["id"]}', encode(approved[s["target"]])) for s in attempted}
        with self._db() as db:
            recorded = set(db.execute(
                "SELECT target, operation, payload FROM horizon_intents WHERE run=?", (run_id,)
            ).fetchall())
        if recorded != expected:
            raise PermissionError("Run snapshot and durable intents disagree")
        return run

    def _claim(self, run, step, operation, payload):
        """Commit immutable intent, debit and run state before provider dispatch."""
        claimed = dict(step, dispatched=True, status="uncertain")
        snapshot = dict(run, remaining=run["remaining"] - 1,
                        steps=[claimed if item is step else item for item in run["steps"]])
        with self._db() as db:
            db.execute("INSERT INTO horizon_intents VALUES (?, ?, ?, ?)",
                       (step["target"], run["id"], operation, encode(payload)))
            updated = db.execute("UPDATE runs SET snapshot=? WHERE id=?", (encode(snapshot), run["id"]))
            if updated.rowcount != 1:
                raise sqlite3.DatabaseError("Missing run during durable claim")
            db.execute("INSERT INTO events(run, detail) VALUES (?, ?)",
                       (run["id"], encode({"event": "charged", "role": "mutation",
                                           "target": step["target"], "operation": operation})))
        step.update(claimed)
        run["remaining"] = snapshot["remaining"]

    def _observe(self, run, target):
        if run["remaining"] < 1:
            return None
        try:
            return self._read(run, target)
        except (ConnectionError, TimeoutError, FileNotFoundError):
            return None

    def _attributes(self, observed, operation, step):
        # Sheets uses the witness, and the other offline adapters expose native operation IDs.
        return observed is not None and observed.operation == operation

    def _certified_fields(self, observed, fresh, authorized):
        return {field: observed.fields[field] for field, value in fresh.items()
                if field != "label" and authorized.get(field) == value}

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
                if authorized is not None and fresh != authorized:
                    # A confirmed mismatch invalidates the unused grant even if
                    # the source later changes back. Keep its provenance in the journal.
                    approved.pop(target)
                    run["approved"] = approved
                    self._save(run, "stage-approval-invalidated", target=target, writes={target: authorized})
                if run["remaining"] < 2:
                    step["status"] = "budget-blocked"
                    continue
                if fresh != authorized:
                    run["proposed"][target] = fresh
                    step["status"] = "needs-approval"
                    continue
                if not dispatch:
                    continue
                self._claim(run, step, operation, fresh)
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
            verified = verified and self._attributes(observed, operation, step)
            if not verified:
                step["status"] = "budget-blocked" if before == 0 else "uncertain"
                self._save(run, "needs-intervention", target=target, reason="Independent evidence is insufficient")
                continue
            assert observed is not None and authorized is not None
            scoped = self._certified_fields(observed, fresh, authorized)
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
