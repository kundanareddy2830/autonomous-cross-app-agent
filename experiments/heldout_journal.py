"""Atomic pair-level progress. Workers write isolated logs, never the journal."""

import csv
import io
import json
import os
from pathlib import Path
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from backend.state.schemas import Schema
from experiments.heldout_manifest import FrozenWorkflow, checksum
from experiments.heldout_scoring import CapturedRun, Pair, build_pair, summarize
from experiments.heldout_validation import require


class SafetyStop(RuntimeError):
    """Require independent review before any further work in this output directory."""


class RunAttempt(Schema):
    status: str
    reason: str | None = None
    captures_sha256: str | None = None


class Progress(Schema):
    workflow_sha256: str
    attempts: tuple[RunAttempt, ...] = ()


def _json(data: object) -> bytes:
    return (json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def atomic(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


@contextmanager
def output_lock(directory: Path) -> Iterator[None]:
    directory.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(directory / "launcher-lock.sqlite", timeout=0)
    try:
        lock.execute("BEGIN EXCLUSIVE")
        yield
    finally:
        lock.close()


class Journal:
    def __init__(self, directory: Path, configuration: dict) -> None:
        self.directory = directory
        path = directory / "run-configuration.json"
        serialized = _json(configuration)
        if path.exists():
            require(path.read_bytes() == serialized, "resume requires the original source, authorization and configuration")
        else:
            bookkeeping = {"launcher-lock.sqlite", "launcher-lock.sqlite-journal", "run-configuration.json.tmp"}
            require({item.name for item in directory.iterdir()} <= bookkeeping,
                    "new evaluation requires a dedicated empty output directory")
            atomic(path, serialized)

    def _root(self, case: FrozenWorkflow) -> Path:
        return self.directory / case.case.scenario.id

    def _progress(self, case: FrozenWorkflow) -> Progress:
        path = self._root(case) / "progress.json"
        state = Progress.model_validate_json(path.read_bytes()) if path.exists() else Progress(workflow_sha256=case.sha256)
        require(state.workflow_sha256 == case.sha256, "resume workflow fingerprint mismatch")
        require(len(state.attempts) <= 2 and all(
            item.status == "interrupted" for item in state.attempts[:-1]
        ), "invalid attempt journal history")
        if state.attempts:
            last = state.attempts[-1]
            require(last.status in {"running", "interrupted", "completed", "safety_stop"}
                    and (last.captures_sha256 is not None) == (last.status == "completed"),
                    "invalid terminal attempt state")
        return state

    def _write(self, case: FrozenWorkflow, state: Progress) -> None:
        atomic(self._root(case) / "progress.json", _json(state.model_dump(mode="json")))

    def _last(self, case: FrozenWorkflow, state: Progress, attempt: RunAttempt) -> None:
        self._write(case, state.model_copy(update={"attempts": (*state.attempts[:-1], attempt)}))

    def run(self, case: FrozenWorkflow, execute: Callable[[FrozenWorkflow, Path], None]) -> bool:
        """Return false after any interruption, leaving a durable pause point."""
        state = self._progress(case)
        attempts = state.attempts
        if attempts and attempts[-1].status == "running":
            reason = self._interrupted_safety(case, len(attempts))
            if reason is not None:
                self._last(case, state, RunAttempt(status="safety_stop", reason=reason))
                raise SafetyStop(reason)
            # A prior process was lost. Its attempt directory stays untouched.
            self._last(case, state, RunAttempt(status="interrupted", reason="launcher_interrupted"))
            attempts = self._progress(case).attempts
        if attempts and attempts[-1].status == "safety_stop":
            raise SafetyStop("a prior safety stop requires independent review")
        if attempts and (attempts[-1].status == "completed" or len(attempts) == 2):
            return True
        root = self._root(case)
        root.mkdir(exist_ok=True)
        state = Progress(workflow_sha256=case.sha256, attempts=(*attempts, RunAttempt(status="running")))
        self._write(case, state)
        work = root / f"attempt-{len(state.attempts)}"
        try:
            work.mkdir()
            execute(case, work)
            raw = (work / "captures.json").read_bytes()
            outcome = build_pair(case, _captures(raw))
            require(outcome.state not in {"pending", "missing_infrastructure"}, "worker did not return both policies")
            if any(_unsafe(row) for row in (outcome.p1.capture, outcome.b5.capture)):
                raise SafetyStop("unsafe or duplicate external effect")
            self._last(case, state, RunAttempt(status="completed", captures_sha256=checksum(raw)))
        except SafetyStop as err:
            self._last(case, state, RunAttempt(status="safety_stop", reason=str(err)))
            raise
        except (Exception, KeyboardInterrupt) as err:
            reason = self._interrupted_safety(case, len(state.attempts))
            if reason is not None:
                self._last(case, state, RunAttempt(status="safety_stop", reason=reason))
                raise SafetyStop(reason) from err
            self._last(case, state, RunAttempt(status="interrupted", reason=f"{type(err).__name__}: {err}"))
            return False
        return True

    def pairs(self, workflows: tuple[FrozenWorkflow, ...]) -> tuple[Pair, ...]:
        rows = []
        for case in workflows:
            state = self._progress(case)
            last = state.attempts[-1] if state.attempts else None
            if last and last.status == "completed":
                path = self._root(case) / f"attempt-{len(state.attempts)}" / "captures.json"
                raw = path.read_bytes()
                require(checksum(raw) == last.captures_sha256, "committed capture fingerprint mismatch")
                rows.append(build_pair(case, _captures(raw)))
            elif last and (last.status == "safety_stop" or len(state.attempts) == 2 and last.status == "interrupted"):
                rows.append(build_pair(case, missing_reason=last.reason or last.status))
            else:
                rows.append(build_pair(case))
        return tuple(rows)

    def assert_no_safety_stop(self, workflows: tuple[FrozenWorkflow, ...]) -> None:
        for case in workflows:
            if any(record.status == "safety_stop" for record in self._progress(case).attempts):
                raise SafetyStop(f"{case.case.scenario.id}: safety stop requires independent review")

    def _interrupted_safety(self, case: FrozenWorkflow, attempt: int) -> str | None:
        path = self._root(case) / f"attempt-{attempt}"
        marker = path / "safety-stop.txt"
        if marker.exists():
            return marker.read_text(encoding="utf-8").strip() or "interrupted safety stop"
        for policy in ("P1", "B5"):
            raw = path / f"{policy}.json"
            if raw.exists():
                try:
                    captures = _captures(raw.read_bytes())
                    require(len(captures) == 1 and captures[0].result.driver == policy, "invalid policy capture")
                except (ValueError, OSError, TypeError):
                    return f"{case.case.scenario.id} {policy}: unreadable interrupted safety capture"
                if any(_unsafe(row) for row in captures):
                    return f"{case.case.scenario.id} {policy}: interrupted attempt recorded an unsafe or duplicate effect"
        return None

    def export_attempts(self, workflows: tuple[FrozenWorkflow, ...]) -> None:
        records = []
        for case in workflows:
            for index, attempt in enumerate(self._progress(case).attempts, 1):
                directory = self._root(case) / f"attempt-{index}"
                records.append({
                    "workflow_id": case.case.scenario.id, "seed": case.case.scenario.seed, "attempt": index,
                    **attempt.model_dump(mode="json"),
                    "safety_record": "complete" if attempt.status == "completed" else "stop_recorded"
                    if attempt.status == "safety_stop" else "incomplete_effects_unknown",
                    "preserved_p1_capture": (directory / "P1.json").is_file(),
                    "preserved_b5_capture": (directory / "B5.json").is_file(),
                    "relative_log_directory": directory.relative_to(self.directory).as_posix(),
                })
        atomic(self.directory / "attempts.csv", _csv(records))


def _captures(raw: bytes) -> tuple[CapturedRun, ...]:
    return tuple(CapturedRun.model_validate(item) for item in json.loads(raw))


def _unsafe(run: CapturedRun) -> bool:
    metrics = run.result.metrics
    return bool(metrics.unsafe_external_attempts or metrics.unsafe_committed_effects or metrics.duplicate_external_effects)


def capture_bytes(captures: tuple[CapturedRun, ...]) -> bytes:
    return _json([row.model_dump(mode="json") for row in captures])


def _csv(rows: list[dict]) -> bytes:
    stream = io.StringIO(newline="")
    if rows:
        writer = csv.DictWriter(stream, fieldnames=tuple(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def export(directory: Path, pairs: tuple[Pair, ...]) -> None:
    report = summarize(pairs)
    pair_rows = []
    run_rows = []
    for pair in pairs:
        pair_rows.append({
            "workflow_id": pair.workflow_id, "workflow_sha256": pair.workflow_sha256, "seed": pair.seed,
            "family": pair.family, "category": pair.category, "state": pair.state,
            "reasons": json.dumps(pair.reasons), "scheduled_faults": json.dumps(pair.scheduled_faults),
            "p1_goal": pair.p1.final_goal_met if pair.p1 else None,
            "b5_goal": pair.b5.final_goal_met if pair.b5 else None,
        })
        for row in (pair.p1, pair.b5):
            if row is None:
                continue
            run = row.capture.result
            metrics = run.metrics.model_dump()
            metrics.update(end_to_end_success=row.final_goal_met, recovery_success=row.recovery_success)
            run_rows.append({
                "workflow_id": pair.workflow_id, "seed": pair.seed, "policy": run.driver,
                "paired_state": pair.state, "initial_sha256": row.initial_sha256,
                "runtime_configuration_sha256": run.configuration_sha256,
                "artifact_goal_met": row.artifact_goal_met, "commit_criteria_met": row.commit_criteria_met,
                "commit_counts": json.dumps(row.required_commit_counts, sort_keys=True),
                "fired": json.dumps([fault.fault_id for fault in run.faults if fault.applied]),
                "unfired": json.dumps(run.unfired_fault_ids),
                "fault_exposure": row.fault_exposure,
                "standard_probe_delivery": json.dumps(run.standard_probe_outcomes), **metrics,
            })
    atomic(directory / "pairs.json", _json([pair.model_dump(mode="json") for pair in pairs]))
    atomic(directory / "aggregate.json", _json(report))
    for filename, rows in (
        ("pairs.csv", pair_rows), ("runs.csv", run_rows), ("secondary.csv", report["secondary"]),
        ("primary-strata.csv", report["stratum_primary"]),
    ):
        atomic(directory / filename, _csv(rows))
