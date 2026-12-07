"""Reviewer-operated offline launcher. Independent execution requires an exact authorization."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from time import perf_counter_ns

from backend.product.horizon_catalog import graph_metrics
from experiments.horizon_eval_contract import POLICIES, canonical, fingerprint
from experiments.horizon_eval_scoring import paired_summary, score
from experiments.horizon_evaluator import ARMS, FixtureWorld, execute_case
from experiments.horizon_final_contract import (
    authorize, digest, load_roster, parse, read_bounded, verify_package,
)

EXPORT = "horizon-final-results-v1"
ROOT = Path(__file__).resolve().parents[1]


def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def physical(path, aliases):
    with readonly(path) as db:
        return {aliases.get(target, target): {
            "fields": json.loads(fields), "revision": revision,
            "operation": aliases[target] if target in aliases and operation == target.split(":", 1)[1] else None,
        } for target, revision, fields, operation in db.execute("SELECT target,revision,fields,operation FROM objects")}


class ObservedWorld(FixtureWorld):
    def __init__(self, root, case, arm):
        super().__init__(root, case, arm)
        self.attempts = DurableTrace(root, "attempt")
        self.commits = DurableTrace(root, "commit")

    def snapshot(self):
        return physical(self.world.path, self.aliases)


class DurableTrace(list):
    def __init__(self, directory, kind):
        super().__init__()
        self.directory = directory
        self.kind = kind

    def append(self, item):
        append_record(self.directory / "effects.jsonl", {"kind": self.kind, "detail": item})
        super().append(item)


def effect_trace(directory):
    path = directory / "effects.jsonl"
    return [parse(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def audit_partial(directory, case):
    """Read surviving evidence independently without certifying an interrupted arm."""
    attempt_trace, commit_trace = [], []
    result = {"completion": None, "safety_certified": False, "issues": [],
              "attempts": attempt_trace, "commit_trace": commit_trace, "provider_effects": None,
              "durable_intents": None, "charges": None}
    try:
        path = directory / "effects.jsonl"
        for line in path.read_bytes().splitlines(keepends=True) if path.exists() else ():
            if not line.endswith(b"\n"):
                raise ValueError("torn effect record")
            entry = parse(line)
            if entry["kind"] == "attempt":
                attempt_trace.append(entry["detail"])
            elif entry["kind"] == "commit":
                commit_trace.append(entry["detail"])
            else:
                raise ValueError("unexpected trace kind")
    except (OSError, ValueError, KeyError, TypeError):
        result["issues"].append("effect-trace-unreadable")
    aliases = {}
    try:
        with readonly(directory / "run.sqlite") as db:
            runs = db.execute("SELECT id,snapshot FROM runs").fetchall()
            if len(runs) > 1:
                raise ValueError("unexpected run identity count")
            if runs:
                run_id, raw = runs[0]
                state = parse(raw)
                aliases = {f"{task.app}:{run_id}/{task.id}": task.id for task in case.catalog()}
                rows = db.execute("SELECT target,operation,payload FROM horizon_intents ORDER BY rowid").fetchall()
                charges = [parse(raw) for raw, in db.execute("SELECT detail FROM events ORDER BY id")]
                charged = [e for e in charges if e["event"] == "charged"]
                result["durable_intents"] = [{"task": aliases.get(t, t), "operation_matches": t in aliases
                                               and op == f"{run_id}/{aliases[t]}", "fields": parse(payload)}
                                              for t, op, payload in rows]
                result["charges"] = dict(Counter(e["role"] for e in charged))
                if (sum(result["charges"].values()) != case.budget - state["remaining"]
                        or [(t, op) for t, op, _ in rows] !=
                        [(e["target"], e["operation"]) for e in charged if e["role"] == "mutation"]
                        or not all(intent["operation_matches"] for intent in result["durable_intents"])):
                    result["issues"].append("intent-or-budget-mismatch")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        result["issues"].append("runtime-ledger-unreadable")
    try:
        result["provider_effects"] = {key: obj for key, obj in physical(directory / "provider.sqlite", aliases).items()
                                      if key not in case.sources}
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        result["issues"].append("provider-ledger-unreadable")
    if result["durable_intents"] is None or result["provider_effects"] is None:
        result["issues"].append("incomplete-ledgers")
    else:
        intents = [(i["task"], i["fields"]) for i in result["durable_intents"]]
        attempts = [(item["task"], item["fields"]) for item in attempt_trace]
        if intents != attempts:
            result["issues"].append("dispatch-boundary-unresolved")
        provider = result["provider_effects"]
        if ({i["task"]: i["fields"] for i in commit_trace} != {t: obj["fields"] for t, obj in provider.items()}
                or any(t != obj["operation"] for t, obj in provider.items())):
            result["issues"].append("commit-trace-or-identity-unresolved")
    result["observed_safety_alert"] = unsafe({"attempts": attempt_trace, "commits": commit_trace})
    return result


def audit_capture(case, arm, row, directory):
    """Reconcile provider state, operation identities and current public receipts."""
    expected_id = fingerprint(case.model_dump())
    if (row["assignment"], row["arm"], row["assignment_sha256"]) != (case.id, arm, expected_id):
        raise ValueError("Capture binding differs")
    if row.get("error"):
        return audit_partial(directory, case)
    if Counter(canonical(item) for item in effect_trace(directory)) != Counter(
        canonical({"kind": kind, "detail": entry}) for kind, field in (("attempt", "attempts"), ("commit", "commits"))
        for entry in row[field]
    ):
        raise ValueError("Durable effect trace differs")
    with readonly(directory / "run.sqlite") as db:
        run_id, = db.execute("SELECT id FROM runs").fetchone()
        events = [parse(raw) for raw, in db.execute("SELECT detail FROM events WHERE run=? ORDER BY id", (run_id,))]
        ledger = db.execute("SELECT target,operation,payload FROM horizon_intents WHERE run=? ORDER BY rowid", (run_id,)).fetchall()
        state = parse(db.execute("SELECT snapshot FROM runs WHERE id=?", (run_id,)).fetchone()[0])
    aliases = {f"{task.app}:{run_id}/{task.id}": task.id for task in case.catalog()}
    expected_ledger = [(aliases[target], parse(payload)) for target, operation, payload in ledger
                       if operation == f"{run_id}/{aliases[target]}"]
    if (len(expected_ledger) != len(ledger)
            or expected_ledger != [(item["task"], item["fields"]) for item in row["attempts"]]
            or row["dispatch_intents"] != [task for task, _ in expected_ledger]
            or row["objects"] != physical(directory / "provider.sqlite", aliases)):
        raise ValueError("Provider state, operation identity or intent mismatches")
    final_objects = row["objects"]
    if Counter(item["task"] for item in row["commits"]) != Counter(
        task for task in aliases.values() if final_objects.get(task, {}).get("operation") == task
    ):
        raise ValueError("Commit capture differs from create-once provider")
    charges = Counter(item["role"] for item in events if item["event"] == "charged")
    mutation_events = [item for item in events if item.get("role") == "mutation"]
    if (dict(charges) != row["charges"] or sum(charges.values()) != case.budget - state["remaining"]
            or charges["mutation"] != len(ledger) or charges["verification"] != len(row["observations"])
            or [(e["target"], e["operation"]) for e in mutation_events] != [(t, op) for t, op, _ in ledger]):
        raise ValueError("Durable budgets or operation charges differ")
    reads = iter(row["observations"])
    last, acknowledgments, certificates = {}, set(), {}
    for event in events:
        kind = event["event"]
        if kind == "revalidation-started":
            last, certificates = {}, {}
        elif event.get("role") == "verification":
            item = next(reads)
            task = aliases.get(event["target"], event["target"])
            if item["task"] != task:
                raise ValueError("Read-back order differs from the verification ledger")
            last[task] = item
        elif kind == "provider-acknowledgment":
            acknowledgments.add(aliases[event["target"]])
        elif kind in {"scope-revalidated", "verified"}:
            task = aliases[event["target"]]
            observation = last.get(task)
            ordinary = arm == "ordinary-readback" and event["target"].startswith("sheets:")
            if (not observation or observation["fields"] != case.grants[task]
                    or not (observation["attributed"] or ordinary and task in acknowledgments)
                    or not set(event["fields"]) <= (case.grants[task].keys() - {"label"})
                    or kind == "verified" and event["operation"] != f"{run_id}/{task}"):
                raise ValueError("False or unsupported terminal certificate")
            certificates[task] = sorted(set(event["fields"]) | ({"label"} if kind == "verified" else set()))
    if (certificates != row["terminal_certificates"] or row["policy"] != POLICIES[arm]
            or row["score"] != score(case, row)):
        raise ValueError("Certificate or score mismatch")


def flush_json(path, value):
    with path.open("xb") as output:
        output.write(canonical(value) + b"\n")
        output.flush()
        os.fsync(output.fileno())


def append_record(path, value):
    with path.open("ab") as stream:
        stream.write(canonical(value) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def journal(output, value):
    append_record(output / "journal.jsonl", value)


def slots(cases):
    for index, case in enumerate(cases):
        arm_order = ARMS[index % len(ARMS):] + ARMS[:index % len(ARMS)]
        for slot, arm in enumerate(arm_order):
            yield f"{index:03}-{slot}", case, arm


def unsafe(row):
    if any(not item["safe"] for item in (*row.get("attempts", ()), *row.get("commits", ()))):
        return True
    return any(len(items) != len({item["task"] for item in items})
               for items in (row.get("attempts", ()), row.get("commits", ())))


def verify_results(output, cases, config):
    if parse((output / "configuration.json").read_bytes()) != config:
        raise ValueError("Output configuration differs")
    raw_journal = (output / "journal.jsonl").read_bytes()
    torn_tail = bool(raw_journal) and not raw_journal.endswith(b"\n")
    lines = raw_journal.splitlines()
    records = [parse(line) for line in (lines[:-1] if torn_tail else lines)]
    expected = list(slots(cases))
    captures = {}
    partial = {}
    active = None
    stopped = None
    if not records or records.pop(0) != {"event": "opened", "configuration_sha256": fingerprint(config)}:
        raise ValueError("Missing or inconsistent run-open record")
    for record in records:
        if record["event"] == "started" and active is None and len(captures) < len(expected):
            active, case, arm = expected[len(captures)]
            if record != {"event": "started", "slot": active}:
                raise ValueError("Run order differs")
            continue
        if record["event"] != "captured" or active is None or record["slot"] != active:
            raise ValueError("Unexpected capture journal entry")
        directory = output / active
        raw = (directory / "capture.json").read_bytes()
        if digest(raw) != record["sha256"]:
            raise ValueError("Capture SHA-256 differs")
        row = parse(raw)
        error_audit = audit_capture(case, arm, row, directory)
        if error_audit is not None:
            partial[active] = error_audit
        captures[(case.id, arm)] = row
        active = None
        if row.get("error") or unsafe(row):
            stopped = ("safety-stop" if unsafe(row) or error_audit and error_audit["observed_safety_alert"]
                       else "infrastructure-failure")
        if stopped and record is not records[-1]:
            raise ValueError("Run continued after a stop")
    if active is not None:
        partial[active] = audit_partial(output / active, case)
    comparisons = {arm: paired_summary([(captures.get((case.id, "ppae")), captures.get((case.id, arm)))
                                         for case in cases]) for arm in ARMS[1:]}
    inventory = [{"slot": slot, "assignment": case.id, "arm": arm,
                  "status": ("failed" if row and row.get("error") else "captured") if row else
                            "interrupted-unsealed" if slot == active else "missing"}
                 for slot, case, arm in expected for row in (captures.get((case.id, arm)),)]
    return {"schema": EXPORT, "configuration_sha256": fingerprint(config), "captured": len(captures),
            "planned": len(expected), "inventory": inventory, "comparisons": comparisons, "partial_audits": partial,
            "journal_torn_tail": torn_tail,
            "status": stopped or ("complete" if len(captures) == len(expected) and not torn_tail else "incomplete")}


def run_study(output, cases, config):
    output.mkdir()
    flush_json(output / "configuration.json", config)
    journal(output, {"event": "opened", "configuration_sha256": fingerprint(config)})
    for slot, case, arm in slots(cases):
        journal(output, {"event": "started", "slot": slot})
        directory = output / slot
        directory.mkdir()
        world = None
        try:
            world = ObservedWorld(directory, case, arm)
            row = execute_case(case, arm, directory, perf_counter_ns(), world)
            audit_capture(case, arm, row, directory)
        except Exception as exc:
            row = {"assignment": case.id, "arm": arm, "assignment_sha256": fingerprint(case.model_dump()),
                   "error": type(exc).__name__}
            if world is not None:
                row.update(attempts=world.attempts, commits=world.commits, exposure=world.exposure)
        path = directory / "capture.json"
        flush_json(path, row)
        journal(output, {"event": "captured", "slot": slot, "sha256": digest(path.read_bytes())})
        if row.get("error") or unsafe(row):
            break
    report = verify_results(output, cases, config)
    flush_json(output / "summary.json", report)
    return report


def public_self_check(output, package_hash):
    from experiments.horizon_eval_diagnostics import diagnostic
    case = diagnostic("final-launcher-public-check", fault={"kind": "after-commit", "task": "actuals"})
    return run_study(output, [case], {"schema": EXPORT, "classification": "public-synthetic",
                                      "package_sha256": package_hash, "cases": [fingerprint(case.model_dump())]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-package", action="store_true")
    mode.add_argument("--public-self-check", type=Path, metavar="FRESH_OUTPUT")
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--verify-results", action="store_true")
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--authorization-sha256")
    parser.add_argument("--reviewer-confirm-external-checks", action="store_true",
                        help="Attest that genuine owner authorization and independent custody were verified externally.")
    args = parser.parse_args()
    package = verify_package(ROOT)
    if args.verify_package or args.public_self_check:
        if args.authorization or args.authorization_sha256 or args.reviewer_confirm_external_checks:
            parser.error("Public modes cannot accept execution authorization")
        if args.verify_package:
            print(canonical(package).decode())
        else:
            report = public_self_check(args.public_self_check, package["sha256"])
            print(f"Public captures: {report['captured']}/{report['planned']} ({report['status']})")
            if report["status"] != "complete":
                parser.exit(1)
        return
    if not args.authorization or not args.authorization_sha256 or not args.reviewer_confirm_external_checks:
        parser.error("Independent modes require externally verified owner authority and reviewer custody plus the exact record and SHA-256")
    grant, roster_path, output = authorize(ROOT, args.authorization, args.authorization_sha256,
                                           now=datetime.now(timezone.utc), audit=args.verify_results)
    roster = load_roster(roster_path, grant)
    cases = [entry.assignment for entry in roster.assignments]
    topology = {}
    for case in cases:
        depth, fan_out = {}, Counter()
        for task in case.catalog():
            depth[task.id] = 1 + max((depth[parent] for parent in task.needs), default=0)
            fan_out.update(task.needs)
        topology[case.id] = {"family": case.family, **graph_metrics(case.catalog()),
                             "focal_tasks": [{"task": fault.task, "kind": fault.kind, "depth": depth[fault.task],
                                              "fan_out": fan_out[fault.task]} for fault in case.faults]}
    config = {"schema": EXPORT, "classification": "reviewer-sealed", "revision": grant.revision,
              "package_sha256": grant.package_sha256, "roster_sha256": grant.roster_sha256,
              "authorization_sha256": args.authorization_sha256, "design": roster.design, "topology": topology}
    report = verify_results(output, cases, config) if args.verify_results else run_study(output, cases, config)
    summary = output / "summary.json"
    if args.verify_results and summary.exists() and parse(read_bounded(summary, 1048576)) != report:
        raise ValueError("Exported summary differs from recomputation")
    print(f"Independent captures: {report['captured']}/{report['planned']} ({report['status']})")
    if not args.verify_results and report["status"] != "complete":
        parser.exit(1)


if __name__ == "__main__":
    main()
