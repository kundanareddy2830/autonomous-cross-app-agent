"""One-time developer-authored diagnostic campaign. No network providers."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from experiments.horizon_eval_contract import Assignment, FAMILIES, SIZES, canonical, fingerprint
from experiments.horizon_final_contract import clean_revision, digest, parse, verify_package
from experiments.horizon_final_study import flush_json, public_self_check, run_study, verify_results
from backend.product.horizon_catalog import graph_metrics

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT / "benchmarks/manifests/horizon-developer-roster-v1.json"
PACKAGE = ROOT / "benchmarks/manifests/horizon-developer-package-v1.json"
PROTOCOL = ROOT / "docs/HORIZON_DEVELOPER_STUDY.md"
CLASS = "developer-authored-frozen"
BASE = "54daa5f728bb0fcc04c370cd6576da42989723f1390b06b3430ab3d3e5ac270a"
OUTPUT = ROOT / "results/horizon-developer-frozen-v1"


class DeveloperAssignment(Assignment):
    classification: Literal["developer-authored-frozen"]
    id: str = Field(pattern=r"^internal-[a-z0-9-]{1,50}$")


ARTIFACTS = {
    "reporting": "Revenue ledger|Expense rollup|Variance review|Regional totals|Cash-flow workbook|Invoice exception list|Reconciliation review|Forecast assumptions|Tax provision worksheet|Forecast meeting|Risk brief|Budget exception register|Treasury review|Margin breakdown|Regional review|Adjustment notes|Disclosure checklist|Sign-off meeting|Executive summary draft|Board packet",
    "onboarding": "Joiner roster|Orientation booking|Welcome draft|Equipment allocation|Account checklist|Mentor introduction|Accessibility interview|Training workbook|Payroll checklist|Benefits briefing|Security workshop|Badge register|Team introduction draft|Policy review|First-week booking|Mentor feedback draft|Role checklist|Thirty-day review|Onboarding survey draft|Handover dossier",
    "inventory": "Cycle-count ledger|Receiving window|Supplier inquiry draft|Replenishment worksheet|Cold-storage checklist|Dock assignment|Carrier booking|Quality sampling plan|Quarantine register|Expiry review|Stock transfer schedule|Buyer briefing draft|Exception worksheet|Backorder plan|Warehouse handoff draft|Shrinkage review|Reconciliation worksheet|Audit meeting|Supplier escalation draft|Control dossier",
    "coordination": "Milestone register|Kickoff booking|Stakeholder brief draft|Design acceptance checklist|Capacity plan|Prototype review|Build checklist|Integration test workbook|Readiness review|Rollback procedure|Training booking|Support memo draft|Dependency register|Release window|Incident checklist|Release notes draft|Operations review|Acceptance register|Retrospective booking|Closeout dossier",
}
CONTEXTS = {
    "reporting": ("Regional quarterly close", "Grant-program midyear reporting"),
    "onboarding": ("New warehouse supervisor", "Remote research analyst"),
    "inventory": ("Temperature-controlled supplies", "Seasonal replacement parts"),
    "coordination": ("Warehouse portal rollout", "Accessibility remediation launch"),
}
FAULTS = ("clean", "after-commit", "before-dispatch", "unrelated-edit", "before-commit",
          "relevant-edit", "interrupted", "missing-witness", "conflicting-witness", "budget", "repeated")


def author_roster():
    entries = []
    for fi, family in enumerate(FAMILIES):
        for si, count in enumerate(SIZES):
            for shape in range(2):
                index = (fi * 4 + si) * 2 + shape
                context = CONTEXTS[family][shape]
                kind = FAULTS[index % len(FAULTS)]
                labels = ARTIFACTS[family].split("|")[:count]
                sources = {"drive:brief": {"project": context, "memo": "Internal routing only"}}
                sources.update({f"drive:stage-{i}": {} for i in range(3)})
                nodes, grants, levels, fan_out = [], {}, {}, Counter()
                for i, label in enumerate(labels):
                    identity = f"task-{i+1:02}"
                    app = ("sheets", "calendar", "gmail-draft", "drive")[i % 4]
                    parents = ([i - 1] if 0 < i < 3 else [i - 2] if i >= 3 else []) if not shape else (
                        [] if i < 2 else [i // 2 - 1, i - 1] if i % 4 == 3 else [i // 2 - 1])
                    parents = sorted(set(parents))
                    bindings = {"project": {"origin": "drive:brief", "field": "project"}}
                    source = f"drive:stage-{i % 3}"
                    source_field = f"detail-{i+1:02}"
                    sources[source][source_field] = f"{context} — {label} approval basis"
                    bindings["detail"] = {"origin": source, "field": source_field}
                    for j, parent in enumerate(parents):
                        dependency = f"task-{parent+1:02}"
                        bindings[f"input-{j+1}"] = {"origin": dependency, "field": "detail"}
                        fan_out[dependency] += 1
                    known = {**sources, **grants}
                    grants[identity] = {"label": label, **{k: known[v["origin"]][v["field"]] for k, v in bindings.items()}}
                    levels[identity] = 1 + max((levels[f"task-{p+1:02}"] for p in parents), default=0)
                    nodes.append({"id": identity, "app": app, "label": label, "bindings": bindings})
                sources = {key: value for key, value in sources.items() if value}
                stages = [[task for task, depth in levels.items() if depth == level]
                          for level in range(1, max(levels.values()) + 1)]
                sheets = [node["id"] for node in nodes if node["app"] == "sheets"]
                focal = sheets[-1] if (fi + si + shape) % 2 else sheets[0]
                faults = [] if kind in {"clean", "budget"} else [{"kind": kind, "task": focal}]
                if kind == "repeated":
                    faults = [{"kind": "interrupted", "task": nodes[i]["id"]} for i in (0, count - 1)]
                elif kind in {"relevant-edit", "unrelated-edit"}:
                    field = "project" if kind == "relevant-edit" else "memo"
                    faults[0].update(source="drive:brief", patch={field: sources["drive:brief"][field] + " (revised)"})
                case = DeveloperAssignment.model_validate({
                    "version": "horizon-eval-v2", "classification": CLASS, "id": f"internal-{family}-{count}-{shape+1}",
                    "family": family, "task_count": count, "seed": index, "budget": 3 if kind == "budget" else 400,
                    "tasks": nodes, "sources": sources, "grants": grants, "approval_stages": stages,
                    "goals": grants, "faults": faults,
                })
                model = case.model_dump()
                entries.append({"assignment": model, "sha256": fingerprint(model), "shape": shape,
                                "topology": graph_metrics(case.catalog()),
                                "focal": [{"task": f.task, "kind": f.kind, "depth": levels[f.task],
                                           "fan_out": fan_out[f.task]} for f in case.faults]})
    body = {"classification": CLASS, "version": "horizon-developer-v1", "entries": entries,
            "protocol_sha256": digest(PROTOCOL.read_bytes().replace(b"\r\n", b"\n"))}
    return dict(body, sha256=fingerprint(body))


def load():
    raw = ROSTER.read_bytes()
    saved = parse(raw)
    if canonical(saved) != canonical(author_roster()):
        raise ValueError("Frozen roster or protocol differs from the authored specification")
    cases = [DeveloperAssignment.model_validate(entry["assignment"]) for entry in saved["entries"]]
    if Counter((c.family, c.task_count) for c in cases) != {(f, n): 2 for f in FAMILIES for n in SIZES}:
        raise ValueError("Roster balance differs")
    patterns = [(c.family, c.task_count, tuple(tuple(t.needs) for t in c.catalog())) for c in cases]
    if len(set(patterns)) != 32:
        raise ValueError("Duplicate topology within a family-size cell")
    package = package_manifest()
    if parse(PACKAGE.read_bytes()) != package:
        raise ValueError("Developer package differs")
    return cases, {"schema": "horizon-developer-v1", "classification": CLASS,
                   "revision": clean_revision(ROOT), "package_sha256": package["sha256"],
                   "accepted_package_sha256": BASE,
                   "protocol_sha256": saved["protocol_sha256"], "roster_sha256": saved["sha256"],
                   "roster_file_sha256": digest(raw)}


def package_manifest():
    body = {"classification": CLASS, "accepted_package_sha256": BASE,
            "files": {str(path.relative_to(ROOT).as_posix()): digest(path.read_bytes().replace(b"\r\n", b"\n"))
                      for path in (Path(__file__).resolve(), ROSTER, PROTOCOL)}}
    return dict(body, sha256=fingerprint(body))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("author", "public-test", "execute", "verify"):
        mode.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if verify_package(ROOT)["sha256"] != BASE:
        raise ValueError("Accepted evaluation package differs")
    if args.author:
        flush_json(ROSTER, author_roster())
        flush_json(PACKAGE, package_manifest())
        return
    if args.public_test:
        print(public_self_check(ROOT / "results/horizon-developer-public-check", BASE))
        return
    cases, config = load()
    if args.execute:
        # This separate route is explicitly authorized by the project owner.
        if OUTPUT.exists():
            raise FileExistsError("One-time results already exist")
        config["frozen_at"] = datetime.now(timezone.utc).isoformat()
        config["authorization"] = "Project-owner Codex attachment authorizing the developer-authored frozen campaign"
        print(json.dumps(config), flush=True)
        report = run_study(OUTPUT, cases, config)
    else:
        frozen = parse((OUTPUT / "configuration.json").read_bytes())
        if any(frozen[k] != v for k, v in config.items()):
            raise ValueError("Execution provenance differs")
        report = verify_results(OUTPUT, cases, frozen)
        if (OUTPUT / "summary.json").exists() and parse((OUTPUT / "summary.json").read_bytes()) != report:
            raise ValueError("Saved summary differs from offline verification")
    print(f"{report['captured']}/{report['planned']} captures, {report['status']}", flush=True)


if __name__ == "__main__":
    main()
