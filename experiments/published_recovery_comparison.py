"""Run published recovery components on the public atomic-witness fixtures."""

import argparse
from collections import defaultdict
import importlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from backend.product.provider import Fields, Observation
from backend.product.recovery import RecoveryPolicy
from backend.product.runtime import Runtime
from experiments.commit_witness_development import CASES, SheetsPort, run_case

LIMBO_REVISION = "2db09fba22a0572a70639162a808906409f612a8"
ARMS = ("ppae", "limbo-guard", "zhu-verify-wait")


class LimboPort:
    """Bridge the unmodified upstream guard to the already charged provider action."""

    mode = "simulated"
    tool = "sheets_write"

    def __init__(self, port: SheetsPort, guard_type) -> None:
        self.port = port
        self.account_id = port.account_id
        self.guard = guard_type(episode_id="atomic-witness-match")
        self.tools = {self.tool: SimpleNamespace(contract=SimpleNamespace(
            write=True, identity=lambda args: (args["target"], args["operation"]),
            supports_key=lambda args: False, visibility_sla=lambda args: 0,
            batch_field=None, idempotent=False,
        ))}
        self.events = []
        self.outstanding: dict[str, dict] = {}
        self.observations: dict[str, Observation | None] = {}
        self.trace = []

    def execute(self, name, args, **kwargs) -> dict:
        target = args["target"]
        if target in self.outstanding:
            raise AssertionError("Guard tried a replay without verified no-effect evidence")
        self.events.append(SimpleNamespace(t_start=float(len(self.events))))
        try:
            self.port.create(target, args["operation"], args["fields"])
        except TimeoutError:
            self.outstanding[target] = args
            return {"ok": False, "error": {"type": "timeout"}}
        return {"ok": True, "result": {}}

    def verify(self, name, args, time, *, truth=False):
        assert not truth
        target = args["target"]
        observed = self.port.read(target)
        self.observations[target] = observed
        found = RecoveryPolicy("hypotheses").confirms(
            observed, target=target, operation=args["operation"], expected=args["fields"],
            acknowledged=False, account_id=self.account_id,
        )
        # This contract provides positive attribution. An empty result never
        # proves settlement or no effect, and the adapter offers no safe key.
        return SimpleNamespace(status="found" if found else "unverifiable", detail={})

    def create(self, target: str, operation: str, fields: Fields) -> None:
        if not target.startswith("sheets:"):
            self.port.create(target, operation, fields)
            return
        if not self.guard.execute(self, self.tool, dict(target=target, operation=operation, fields=fields))["ok"]:
            raise TimeoutError("guard retained ambiguous intent")

    def read(self, target: str) -> Observation | None:
        if target not in self.outstanding:
            return self.port.read(target)
        self.observations.pop(target, None)
        observation = self.guard.execute(self, self.tool, self.outstanding[target])
        readback = self.observations.pop(target, None)
        self.trace.append({"target": target, "verified_by_guard": observation["ok"]})
        if observation["ok"]:
            self.outstanding.pop(target)
        return readback if observation["ok"] else None


class VerifyWaitRuntime(Runtime):
    """Documented verify-first priority restricted to ready, unresolved roots."""

    def _load(self, run_id: str) -> dict:
        run = super()._load(run_id)
        # On this workload every focal ambiguous write is a root. Keep the
        # existing executor's full transitive dependency, authorization and cost checks.
        roots = [step for step in run["steps"]
                 if not step["needs"] and step.get("dispatched") and not step.get("acknowledged")]
        root_targets = {step["target"] for step in roots}
        run["steps"] = roots + [step for step in run["steps"] if step["target"] not in root_targets]
        return run


def load_guard(path: Path):
    revision = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output(["git", "-C", str(path), "status", "--porcelain"], text=True).strip()
    if revision != LIMBO_REVISION or dirty:
        raise ValueError("Expected the clean pinned official LIMBO checkout")
    sys.path.insert(0, str(path.resolve()))
    return importlib.import_module("limbo.policies").OutcomeGuard


def summarize(rows: list[dict]) -> dict:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["method"]].append(row)
    result = {}
    for method, group in grouped.items():
        result[method] = {
            "cases": len(group), "exposed": sum(r["fired"] for r in group),
            "completed": sum(r["completion"] for r in group),
            "recovered": sum(r["completion"] and r["fired"] for r in group),
            "preserved": sum(r["independent_preserved"] for r in group),
            "calls": sum(r["calls"] for r in group),
            "verification_calls": sum(r["verification_calls"] for r in group),
            "safety_violations": sum(r["safety_violation"] for r in group),
            "duplicate_attempts": sum(r["duplicates"] for r in group),
            "elapsed_ns": sum(r["elapsed_ns"] for r in group),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limbo", required=True, type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    guard_type = load_guard(args.limbo)
    rows = []
    with TemporaryDirectory(prefix="ppae-published-") as scratch:
        for index, case in enumerate(CASES):
            order = ARMS[index % len(ARMS):] + ARMS[:index % len(ARMS)]
            for method in order:
                root = Path(scratch) / f"{case.name}-{method}"
                bridge = None

                def wrap(port):
                    nonlocal bridge
                    bridge = LimboPort(port, guard_type)
                    return bridge

                row = run_case(root, case, "atomic-witness",
                               wrap=wrap if method == "limbo-guard" else None,
                               runtime_type=VerifyWaitRuntime if method == "zhu-verify-wait" else Runtime)
                rows.append(dict(row, method=method, guard_trace=bridge.trace if bridge else []))
    with args.output.open("x", encoding="utf-8") as archive:
        summary = summarize(rows)
        json.dump({"limbo_revision": LIMBO_REVISION, "summary": summary, "runs": rows}, archive, indent=2)
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
