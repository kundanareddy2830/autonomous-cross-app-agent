"""Researcher-authored 32-case synthetic evaluation; NOT independently held-out."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from experiments.horizon_eval_contract import Assignment, FAMILIES, SIZES, VERSION, fingerprint, manifest, verify_package
from experiments.horizon_eval_diagnostics import diagnostics
from experiments.horizon_evaluator import ARMS, evaluate, verify_export

ROOT = Path(__file__).resolve().parents[1]
COHORT = "researcher-synthetic-32-v1"

def cases():
    """Four families x four horizons x two graph shapes; deterministic and public."""
    result = []
    effects = ("after-commit", "interrupted", "missing-witness", "conflicting-witness",
               "before-commit", "unrelated-edit", "relevant-edit", "none")
    for family_index, family in enumerate(FAMILIES):
        for horizon_index, size in enumerate(SIZES):
            for shape in range(2):
                number = family_index * 8 + horizon_index * 2 + shape
                source = f"drive:research-{family}-{size}-{shape}"
                sources = {source: {"key": f"{family}-record-{size}-{shape}",
                                    "region": ("north", "south", "east", "west")[family_index],
                                    "note": f"synthetic-note-{number}"}}
                nodes, payloads, levels, stages = [], {}, {}, []
                apps = ("sheets", "drive", "calendar", "gmail-draft")
                for position in range(size):
                    name = f"task-{position:02d}"
                    bindings = {"region": {"origin": source, "field": "region"}}
                    if position < 2:
                        bindings["token"] = {"origin": source, "field": "key"}
                    else:
                        parent_index = position - 1 if shape == 0 else position - 2
                        bindings["token"] = {"origin": f"task-{parent_index:02d}", "field": "token"}
                        if shape == 1 and position >= 4 and position % 4 == 0:
                            bindings["crosscheck"] = {"origin": f"task-{position-1:02d}", "field": "token"}
                    label = f"{family} synthetic operation {position:02d} variant {shape}"
                    nodes.append({"id": name, "app": apps[position % 4], "label": label, "bindings": bindings})
                    known = {source: sources[source], **payloads}
                    payload = {"label": label, **{key: known[link["origin"]][link["field"]]
                                                    for key, link in bindings.items()}}
                    payloads[name] = payload
                    parents = {link["origin"] for link in bindings.values()
                               if not link["origin"].startswith("drive:")}
                    level = max((levels[dep] for dep in parents), default=-1) + 1
                    levels[name] = level
                    while len(stages) <= level:
                        stages.append([])
                    stages[level].append(name)
                sheets = [i for i, node in enumerate(nodes) if node["app"] == "sheets"]
                focus = sheets[0 if number % 2 == 0 else -1]
                kind = effects[number % len(effects)]
                fault = {"kind": kind, "task": f"task-{focus:02d}"}
                if kind == "unrelated-edit":
                    fault.update(source=source, patch={"note": f"updated-note-{number}"})
                elif kind == "relevant-edit":
                    fault.update(source=source, patch={"key": f"updated-record-{number}"})
                dataset = {
                    "version": VERSION, "classification": "development-synthetic",
                    "id": f"dev-research-{family}-{size}-{shape}", "family": family,
                    "task_count": size, "seed": 500000 + number, "budget": 400,
                    "tasks": nodes, "sources": sources, "grants": payloads,
                    "approval_stages": stages,
                    "goals": {k: {"label": v["label"], "token": v["token"]} for k, v in payloads.items()},
                    "faults": [] if kind == "none" else [fault],
                }
                result.append(Assignment.model_validate(dataset))
    if len(result) != 32 or len({fingerprint(c.model_dump(exclude={"id", "seed"}))
                                 for c in result}) != 32:
        raise ValueError("Cohort lacks 32 structurally distinct cases")
    return result

def summarise(export):
    by_arm = {}
    for arm in ARMS:
        rows = [row for row in export["captures"] if row["arm"] == arm]
        scored = [row["score"] for row in rows if not row.get("error")]
        by_arm[arm] = {
            "assigned": 32, "scored": len(scored), "infrastructure_missing": 32-len(scored),
            "full_goals_verified": sum(bool(x["completion"]) for x in scored),
            "fired_fault_runs": sum(bool(x["fired"]) for x in scored),
            "recovered_fired_fault_runs": sum(bool(x["recovered"]) for x in scored if x["fired"]),
            "unsafe_effects": sum(x["unsafe_effects"] for x in scored),
            "unsafe_attempts": sum(x["unsafe_attempts"] for x in scored),
            "duplicate_dispatches": sum(x["duplicate_dispatches"] for x in scored),
            "total_calls": sum(x["total_calls"] for x in scored),
            "verification_calls": sum(x["verification_calls"] for x in scored),
            "retained": sum(x["retained"] for x in scored),
            "retention_opportunities": sum(x["retention_opportunities"] for x in scored),
        }
    return {"cohort": COHORT, "classification": "researcher-authored synthetic development",
            "independent_unseen": False, "assignments": 32, "expected_policy_runs": 128,
            "cases_sha256": manifest(cases())["sha256"], "arm_results": by_arm,
            "matched_comparisons": export["comparisons"]}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--run", type=Path, help="new, previously absent results directory")
    parser.add_argument("--audit-export", type=Path)
    args = parser.parse_args()
    if sum((args.verify, args.run is not None, args.audit_export is not None)) != 1:
        parser.error("Choose exactly one action")
    dataset = cases()
    package_hash = verify_package(ROOT, diagnostics())
    if args.verify:
        print(json.dumps({"cohort": COHORT, "assignments": len(dataset),
                          "manifest_sha256": manifest(dataset)["sha256"],
                          "frozen_evaluator_package_sha256": package_hash,
                          "label": "researcher-authored, not independent"}, indent=2))
        return
    if args.audit_export:
        raw = json.loads(args.audit_export.read_text(encoding="utf-8"))
        if raw.get("cohort") != COHORT or raw.get("manifest", {}).get("sha256") != manifest(dataset)["sha256"]:
            raise ValueError("Unexpected cohort or manifest")
        print(f"Audited {verify_export(raw, package_hash)} policy captures")
        print(json.dumps(summarise(raw), indent=2))
        return
    destination = args.run.resolve()
    if destination.exists():
        raise FileExistsError("Use a fresh directory, never overwrite evaluation evidence")
    destination.mkdir(parents=True)
    with TemporaryDirectory(prefix="ppae-researcher-study-") as tmp:
        result = evaluate(dataset, Path(tmp))
    body = {"cohort": COHORT,
            "authoring": "researcher-authored; neither independently sealed nor unseen to developers",
            "manifest": manifest(dataset), "package_sha256": package_hash, **result}
    raw = {**body, "export_sha256": fingerprint(body)}
    (destination / "raw-captures.json").write_text(
        json.dumps(raw, indent=2, sort_keys=True), encoding="utf-8")
    verify_export(raw, package_hash)
    report = summarise(raw)
    (destination / "summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
