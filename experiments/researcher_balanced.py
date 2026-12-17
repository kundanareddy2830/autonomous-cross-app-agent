"""Balanced researcher-authored synthetic follow-up evaluation.

This public development study balances eight fault conditions against four task
lengths and four workflow families. It is NOT reviewer-independent or unseen.
The underlying recovery policies, evaluator, and frozen package are unchanged.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.horizon_eval_contract import (
    Assignment, FAMILIES, SIZES, fingerprint, manifest, verify_package,
)
from experiments.horizon_eval_diagnostics import diagnostics
from experiments.horizon_evaluator import ARMS, evaluate, verify_export
from experiments.researcher_cohort import cases as original_cases

ROOT = Path(__file__).resolve().parents[1]
COHORT = "researcher-balanced-128-v1"
CONDITIONS = (
    "after-commit", "interrupted", "missing-witness", "conflicting-witness",
    "before-commit", "unrelated-edit", "relevant-edit", "none",
)
CASES = len(FAMILIES) * len(SIZES) * len(CONDITIONS)
EXPECTED_RUNS = CASES * len(ARMS)


def cases():
    """Fully cross family × horizon × fault; balance two topology variants.

    There are 128 cases (4 families × 4 horizons × 8 fault conditions).
    For each (horizon, fault), two families use the chain topology and two
    use the branch topology; each (family, horizon) occurs at both shapes.
    Task and source content are rederived, not substituted after approval.
    """
    originals = {(c.family, c.task_count, c.id.rsplit("-", 1)[-1]): c
                 for c in original_cases()}
    result = []
    for family_index, family in enumerate(FAMILIES):
        for horizon_index, size in enumerate(SIZES):
            for replication in range(4):
                for shape in range(2):
                    kind = CONDITIONS[(replication * 2 + shape + family_index % 2
                                       + horizon_index * 2) % len(CONDITIONS)]
                    base = originals[family, size, str(shape)].model_dump()
                    serial = (family_index * len(SIZES) + horizon_index) * 8 + replication * 2 + shape
                    base["id"] = f"dev-balanced-{family}-{size}-{replication}-{shape}"
                    base["seed"] = 600000 + serial
                    source = next(iter(base["sources"]))
                    src = base["sources"][source]
                    src["key"] = f"{family}-item-{size}-{replication}-{shape}"
                    src["region"] = f"zone-{family_index}-{replication}"
                    src["note"] = f"unrelated-note-{serial}"
                    for position, node in enumerate(base["tasks"]):
                        node["label"] = f"{family} {size}-step case {replication}-{shape} operation {position}"
                    # Exact grants and goal predicates must reflect the new
                    # source fields; the evaluator separately verifies them.
                    observed = dict(base["sources"])
                    grants = {}
                    for node in base["tasks"]:
                        payload = {"label": node["label"], **{
                            key: observed[link["origin"]][link["field"]]
                            for key, link in node["bindings"].items()
                        }}
                        observed[node["id"]] = payload
                        grants[node["id"]] = payload
                    base["grants"] = grants
                    base["goals"] = {name: {"label": payload["label"], "token": payload["token"]}
                                     for name, payload in grants.items()}
                    sheet_tasks = [node["id"] for node in base["tasks"] if node["app"] == "sheets"]
                    # Alternate earlier/later focal positions independently of
                    # fault kind within each length, where multiple Sheets exist.
                    focus = sheet_tasks[0 if family_index % 2 == 0 else -1]
                    fault = {"kind": kind, "task": focus}
                    if kind == "unrelated-edit":
                        fault.update(source=source, patch={"note": f"new-unrelated-note-{serial}"})
                    elif kind == "relevant-edit":
                        fault.update(source=source, patch={"key": f"new-relevant-key-{serial}"})
                    base["faults"] = [] if kind == "none" else [fault]
                    result.append(Assignment.model_validate(base))
    assert len(result) == CASES
    assert len({fingerprint(c.model_dump(exclude={"id", "seed"})) for c in result}) == CASES
    assert Counter((c.family, c.task_count,
                    c.faults[0].kind if c.faults else "none") for c in result) == {
        (family, length, kind): 1
        for family in FAMILIES for length in SIZES for kind in CONDITIONS
    }
    # Two chain and two branched cases per (horizon,fault) across four families.
    for length in SIZES:
        for kind in CONDITIONS:
            shapes = [int(c.id.rsplit("-", 1)[-1])
                      for c in result if c.task_count == length
                      and (c.faults[0].kind if c.faults else "none") == kind]
            assert sorted(shapes) == [0, 0, 1, 1]
    return result


def summarise(export):
    report = {"cohort": COHORT,
              "classification": "researcher-authored balanced synthetic development",
              "independent_unseen": False, "assignments": CASES,
              "expected_policy_runs": EXPECTED_RUNS,
              "cases_sha256": export["manifest"]["sha256"],
              "methods": {}, "matched_comparisons": export["comparisons"],
              "by_length_and_condition": []}
    captures = {(r["assignment"], r["arm"]): r for r in export["captures"]}
    for arm in ARMS:
        scored = [r["score"] for r in export["captures"] if r["arm"] == arm and not r.get("error")]
        report["methods"][arm] = {
            "scored": len(scored), "assigned": CASES,
            "completed": sum(bool(s["completion"]) for s in scored),
            "fired_fault_runs": sum(bool(s["fired"]) for s in scored),
            "recovered_fault_runs": sum(bool(s["recovered"]) for s in scored if s["fired"]),
            "unsafe_effects": sum(s["unsafe_effects"] for s in scored),
            "unsafe_attempts": sum(s["unsafe_attempts"] for s in scored),
            "duplicate_dispatches": sum(s["duplicate_dispatches"] for s in scored),
            "duplicate_commits": sum(s["duplicate_commits"] for s in scored),
            "total_calls": sum(s["total_calls"] for s in scored),
            "verification_calls": sum(s["verification_calls"] for s in scored),
            "retained": sum(s["retained"] for s in scored),
            "retention_opportunities": sum(s["retention_opportunities"] for s in scored),
        }
    for length in SIZES:
        for condition in CONDITIONS:
            matched = [c for c in cases() if c.task_count == length
                       and (c.faults[0].kind if c.faults else "none") == condition]
            item = {"task_count": length, "condition": condition, "cases": len(matched)}
            for arm in ARMS:
                rows = [captures[c.id, arm] for c in matched]
                item[arm] = {
                    "scored": sum(not r.get("error") for r in rows),
                    "completed": sum(bool(r["score"]["completion"]) for r in rows if not r.get("error")),
                    "fired": sum(bool(r["score"]["fired"]) for r in rows if not r.get("error")),
                    "unsafe_effects": sum(r["score"]["unsafe_effects"] for r in rows if not r.get("error")),
                    "duplicate_dispatches": sum(r["score"]["duplicate_dispatches"]
                                                for r in rows if not r.get("error")),
                }
            report["by_length_and_condition"].append(item)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--run", type=Path)
    mode.add_argument("--audit-export", type=Path)
    args = parser.parse_args()
    dataset = cases()
    package_sha = verify_package(ROOT, diagnostics())
    if args.verify:
        print(json.dumps({"cohort": COHORT, "cases": len(dataset), "policy_runs": EXPECTED_RUNS,
                          "balanced_cells": len(FAMILIES)*len(SIZES)*len(CONDITIONS),
                          "manifest_sha256": manifest(dataset)["sha256"],
                          "frozen_evaluator_package_sha256": package_sha,
                          "independent_unseen": False}, indent=2))
        return
    if args.audit_export:
        export = json.loads(args.audit_export.read_text(encoding="utf-8"))
        if export.get("cohort") != COHORT or export.get("manifest", {}).get("sha256") != manifest(dataset)["sha256"]:
            raise ValueError("The export does not match the balanced cohort")
        count = verify_export(export, package_sha)
        if count != EXPECTED_RUNS:
            raise ValueError("Incomplete balanced cohort")
        print(json.dumps(summarise(export), indent=2))
        return
    dest = args.run.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="ppae-balanced-evaluation-") as scratch:
        evaluated = evaluate(dataset, Path(scratch))
    body = {
        "cohort": COHORT, "classification_note": "researcher-authored public development diagnostics",
        "manifest": manifest(dataset), "package_sha256": package_sha, **evaluated
    }
    export = {**body, "export_sha256": fingerprint(body)}
    raw = dest / "raw-captures.json"
    raw.write_text(json.dumps(export, indent=2, sort_keys=True), encoding="utf-8")
    if verify_export(export, package_sha) != EXPECTED_RUNS:
        raise ValueError("Unexpected policy-run count")
    summary = summarise(export)
    (dest / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "by_length_and_condition"}, indent=2))
    print("Detailed length × condition metrics saved to", dest / "summary.json")


if __name__ == "__main__":
    main()
