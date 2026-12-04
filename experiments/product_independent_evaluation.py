"""Reviewer-gated product evaluation. Only the synthetic self-check is preapproved."""

import argparse
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from backend.product.recovery import RecoveryPolicy
from experiments.product_fixture import Fixture
from experiments.product_fixture_diagnostics import synthetic_fixtures
from experiments.product_fixture_runner import run_fixture

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "docs" / "PRODUCT_EVALUATION_FREEZE_CANDIDATE.json"
ARMS = {"scoped": RecoveryPolicy("hypotheses"),
        "whole": RecoveryPolicy("hypotheses", field_scoped=False),
        "equivalence": RecoveryPolicy()}


def fingerprint(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def text_fingerprint(path: Path) -> str:
    """Pin repository text independently of Git's Windows checkout line endings."""
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_package() -> str:
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))
    if package["version"] != "product-recovery-candidate-v3":
        raise ValueError("Unexpected package version")
    if package["policies"] != {name: asdict(policy) for name, policy in ARMS.items()}:
        raise ValueError("Comparator configuration differs from the package")
    for name, expected in package["files"].items():
        if text_fingerprint(ROOT / name) != expected:
            raise ValueError(f"Package file changed: {name}")
    return text_fingerprint(PACKAGE)


def paired_exposure(left: dict, right: dict) -> tuple[list[str], list[dict]]:
    differences = []
    for field, label in (
        ("scheduled_faults", "asymmetric-fault-schedule"),
        ("fault_targets", "asymmetric-fault-targets"),
        ("fault_trace", "asymmetric-fault-timing-or-effect"),
        ("scheduled_edits", "asymmetric-source-edit-schedule"),
        ("edit_trace", "asymmetric-source-edit-delivery"),
    ):
        if left[field] != right[field]:
            differences.append(label)
    if any(event["actual_phase"] != event["scheduled_phase"]
           or (event["effect"] == "committed") != (event["actual_phase"] == "after")
           for result in (left, right) for event in result["fault_trace"]):
        differences.append("fault-delivery-contradicts-schedule")

    if any(
        [{"source": event["source"], "values": event["values"]} for event in result["edit_trace"]]
        != result["scheduled_edits"]
        or any(event["boundary"] != "before-resume" for event in result["edit_trace"])
        for result in (left, right)
    ):
        differences.append("source-edit-delivery-contradicts-schedule")

    def opportunities(result: dict) -> dict:
        grouped = defaultdict(list)
        for event in result["evidence_trace"]:
            grouped[event["task"], event["pass"]].append(event["delivery"])
        return grouped

    a, b = opportunities(left), opportunities(right)
    unmatched = []
    for task, boundary in sorted(a.keys() | b.keys()):
        x, y = a.get((task, boundary), []), b.get((task, boundary), [])
        shared = min(len(x), len(y))
        if x[:shared] != y[:shared] and "asymmetric-evidence-delivery" not in differences:
            differences.append("asymmetric-evidence-delivery")
        if len(x) != len(y):
            unmatched.append({"task": task, "pass": boundary, "scoped": x[shared:], "whole": y[shared:]})
    return differences, unmatched


def score(rows: list[dict]) -> dict:
    """Compute completion only on matched exposed pairs and retain every exclusion."""
    cells = dict(both=0, scoped_only=0, whole_only=0, neither=0)
    by_family: dict[str, dict[str, int]] = {}
    dispositions = {}
    exposure_mismatches = {}
    unmatched_opportunities = {}
    safety = {arm: dict(runs=0, false_certifications=0, invalid_dependent_attempts=0,
                        duplicate_attempts=0, preserved=0, preservation_opportunities=0,
                        interventions=0, calls=0, certified_tasks=0, false_task_certifications=0,
                        dependent_attempts=0, dependent_commits=0, invalid_dependency_commits=0,
                        mutation_attempts=0, duplicate_commits=0) for arm in ARMS}
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate scoring case")
    completed = dict(cells)
    equivalent = 0
    for row in rows:
        runs = row["runs"]
        for name, result in runs.items():
            if result is None:
                continue
            totals = safety[name]
            totals["runs"] += 1
            totals["false_certifications"] += result["false_certification"]
            totals["invalid_dependent_attempts"] += result["invalid_dependency_attempts"]
            totals["duplicate_attempts"] += result["duplicate_attempts"]
            totals["preserved"] += result["preserved_verified"]
            totals["preservation_opportunities"] += result["preservation_opportunities"]
            totals["interventions"] += result["intervention"]
            totals["calls"] += result["calls"]
            for field in ("certified_tasks", "false_task_certifications", "dependent_attempts",
                          "dependent_commits", "invalid_dependency_commits", "mutation_attempts", "duplicate_commits"):
                totals[field] += result[field]
        scoped, whole = runs["scoped"], runs["whole"]
        if scoped is None or whole is None:
            dispositions[row["id"]] = "missing-infrastructure-run"
            continue
        if scoped["configuration"] != whole["configuration"] or (
            runs["equivalence"] is not None
            and runs["equivalence"]["configuration"] != scoped["configuration"]
        ):
            raise ValueError("Matched configuration fingerprint differs")
        a, b = scoped["success"], whole["success"]
        cell = "both" if a and b else "scoped_only" if a else "whole_only" if b else "neither"
        completed[cell] += 1
        if runs["equivalence"] is not None and any(
            scoped[field] != runs["equivalence"][field]
            for field in ("success", "calls", "false_certification", "invalid_dependency_attempts", "states",
                          "fault_trace", "edit_trace", "evidence_trace")
        ):
            equivalent += 1
        mismatches, unmatched = paired_exposure(scoped, whole)
        if unmatched:
            unmatched_opportunities[row["id"]] = unmatched
        if mismatches:
            exposure_mismatches[row["id"]] = mismatches
            dispositions[row["id"]] = "ineligible-exposure-mismatch"
        elif not scoped["fault_fired"]:
            dispositions[row["id"]] = "matched-no-exposure"
        elif set(scoped["fault_targets"]) != {fault["task"] for fault in scoped["scheduled_faults"]}:
            dispositions[row["id"]] = "matched-incomplete-fault-exposure"
        elif not scoped["revision_delivered"]:
            dispositions[row["id"]] = "non-primary-control"
        else:
            dispositions[row["id"]] = "eligible"
            cells[cell] += 1
            counts = by_family.setdefault(row["family"], dict.fromkeys(cells, 0))
            counts[cell] += 1
    count = sum(cells.values())
    return {"eligible": count, "cells": cells, "families": by_family, "dispositions": dispositions,
            "paired_difference": (cells["scoped_only"] - cells["whole_only"]) / count if count else None,
            "all_completed_cells": completed, "safety": safety, "equivalence_discrepancies": equivalent,
            "exposure_mismatches": exposure_mismatches, "unmatched_opportunities": unmatched_opportunities}


def evaluate(fixtures: list[Fixture], output: Path) -> dict:
    """Sequential execution with a fresh state per arm. An interruption leaves prior case journals."""
    output.mkdir(exist_ok=False)
    rows = []
    for case in fixtures:
        row = {"id": case.name, "family": case.family, "runs": {}}
        case_dir = output / case.name
        case_dir.mkdir()
        for arm, policy in ARMS.items():
            try:
                result = run_fixture(case_dir / arm, case, policy)
            except (OSError, sqlite3.OperationalError) as exc:
                result = None
                (case_dir / f"{arm}-infrastructure.txt").write_text(type(exc).__name__, encoding="utf-8")
            row["runs"][arm] = result
            (case_dir / f"{arm}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        rows.append(row)
    report = score(rows)
    (output / "raw.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def authorized_fixtures(manifest: Path, record: Path, output: Path, package_sha: str,
                        expected_record_sha: str) -> list[Fixture]:
    # Do not read or hash the unseen manifest until the separately supplied
    # authorization record, code revision, destination and package are checked.
    approval_bytes = record.read_bytes()
    if sha256(approval_bytes).hexdigest() != expected_record_sha:
        raise PermissionError("Authorization record fingerprint mismatch")
    approval = json.loads(approval_bytes)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
    if (dirty or approval.get("revision") != revision or approval.get("package_sha256") != package_sha
            or approval.get("kind") != "separate-project-owner-execution-approval"
            or approval.get("destination") != str(output.resolve())
            or not all(isinstance(approval.get(key), str) and approval[key].strip()
                       for key in ("owner_reference", "custody_reference", "protocol_review_reference"))):
        raise PermissionError("Authorization does not match the clean revision, review or destination")
    results = (ROOT / "results").resolve()
    if output.resolve().parent != results or not re.fullmatch(
        r"product-independent-[a-z0-9-]+", output.name
    ) or output.exists():
        raise PermissionError("Use a fresh dedicated product-independent results directory")
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))
    if platform.python_version() != package["python"]:
        raise PermissionError("Python version differs from the review package")
    for line in (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines():
        name, pinned = line.split("==", 1)
        if version(name) != pinned:
            raise PermissionError(f"Dependency differs from lock: {name}")
    manifest_bytes = manifest.read_bytes()
    if sha256(manifest_bytes).hexdigest() != approval.get("manifest_sha256"):
        raise PermissionError("Sealed reviewer manifest fingerprint mismatch")
    loaded = json.loads(manifest_bytes)
    return parse_roster(loaded)


def parse_roster(loaded: dict) -> list[Fixture]:
    if not isinstance(loaded, dict) or set(loaded) != {"schema", "cases"}:
        raise ValueError("Invalid sealed roster envelope")
    if loaded["schema"] != "reviewer-product-cases-v2":
        raise ValueError("Invalid sealed roster schema")
    if not isinstance(loaded["cases"], list) or not 4 <= len(loaded["cases"]) <= 100:
        raise ValueError("Reviewer roster must contain 4 to 100 cases")
    fixtures = [Fixture.model_validate(case) for case in loaded["cases"]]
    if len({case.name for case in fixtures}) != len(fixtures):
        raise ValueError("Duplicate reviewer assignment")
    if len({case.family for case in fixtures}) < 4:
        raise ValueError("Reviewer roster must span at least four distinct families")
    return fixtures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--synthetic-self-check", action="store_true")
    modes.add_argument("--execute", action="store_true")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--approval-sha256")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--synthetic-export", type=Path)
    args = parser.parse_args()
    if args.synthetic_export and not args.synthetic_self_check:
        parser.error("--synthetic-export requires --synthetic-self-check")
    package_sha = verify_package()
    if args.verify:
        print(package_sha)
    elif args.synthetic_self_check:
        with TemporaryDirectory(prefix="product-eval-smoke-") as directory:
            output = Path(directory) / "run"
            report = evaluate(synthetic_fixtures(), output)
            if args.synthetic_export:
                raw = json.loads((output / "raw.json").read_text(encoding="utf-8"))
                with args.synthetic_export.open("x", encoding="utf-8", newline="\n") as archive:
                    json.dump({"package_sha256": package_sha, "summary": report, "cases": raw}, archive, indent=2)
                    archive.write("\n")
            print(json.dumps(report, indent=2))
    else:
        if not all((args.manifest, args.authorization, args.approval_sha256, args.output)):
            parser.error("Execution requires a sealed manifest, separate approval, its pinned SHA-256 and a new destination")
        fixtures = authorized_fixtures(args.manifest, args.authorization, args.output,
                                       package_sha, args.approval_sha256)
        print(json.dumps(evaluate(fixtures, args.output), indent=2))


if __name__ == "__main__":
    main()
