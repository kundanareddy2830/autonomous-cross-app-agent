"""Reviewer-gated product evaluation. Only the synthetic self-check is preapproved."""

import argparse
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
from experiments.product_recovery_development import CALENDAR, Case, run_case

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
    if package["version"] != "product-recovery-candidate-v1":
        raise ValueError("Unexpected package version")
    if package["policies"] != {name: asdict(policy) for name, policy in ARMS.items()}:
        raise ValueError("Comparator configuration differs from the package")
    for name, expected in package["files"].items():
        if text_fingerprint(ROOT / name) != expected:
            raise ValueError(f"Package file changed: {name}")
    return text_fingerprint(PACKAGE)


def score(rows: list[dict]) -> dict:
    """Compute completion only on matched exposed pairs and retain every exclusion."""
    cells = dict(both=0, scoped_only=0, whole_only=0, neither=0)
    by_family: dict[str, dict[str, int]] = {}
    dispositions = {}
    safety = {arm: dict(runs=0, false_certifications=0, invalid_dependent_attempts=0,
                        duplicate_attempts=0, preserved=0, preservation_opportunities=0,
                        interventions=0, calls=0, certified_tasks=0, false_task_certifications=0,
                        dependent_attempts=0, dependent_commits=0, invalid_dependency_commits=0,
                        mutation_attempts=0) for arm in ARMS}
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
                          "dependent_commits", "invalid_dependency_commits", "mutation_attempts"):
                totals[field] += result[field]
        scoped, whole = runs["scoped"], runs["whole"]
        if scoped is None or whole is None:
            dispositions[row["id"]] = "missing-infrastructure-run"
            continue
        a, b = scoped["success"], whole["success"]
        cell = "both" if a and b else "scoped_only" if a else "whole_only" if b else "neither"
        completed[cell] += 1
        if runs["equivalence"] is not None and any(
            scoped[field] != runs["equivalence"][field]
            for field in ("success", "calls", "false_certification", "invalid_dependency_attempts", "states")
        ):
            equivalent += 1
        if scoped["fault_fired"] != whole["fault_fired"]:
            dispositions[row["id"]] = "asymmetric-fault"
        elif not scoped["fault_fired"]:
            dispositions[row["id"]] = "matched-no-exposure"
        elif scoped["revision_delivered"] != whole["revision_delivered"]:
            dispositions[row["id"]] = "asymmetric-revision"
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
            "all_completed_cells": completed, "safety": safety, "equivalence_discrepancies": equivalent}


def evaluate(fixtures: list[tuple[str, Case]], output: Path) -> dict:
    """Sequential execution with a fresh state per arm. An interruption leaves prior case journals."""
    output.mkdir(exist_ok=False)
    rows = []
    for family, case in fixtures:
        row = {"id": case.name, "family": family, "edit": case.edit, "runs": {}}
        case_dir = output / case.name
        case_dir.mkdir()
        for arm, policy in ARMS.items():
            try:
                result = run_case(case_dir / arm, case, policy)
            except (OSError, sqlite3.OperationalError) as exc:
                result = None
                (case_dir / f"{arm}-infrastructure.txt").write_text(type(exc).__name__, encoding="utf-8")
            row["runs"][arm] = result
            (case_dir / f"{arm}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        rows.append(row)
    report = score(rows)
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def authorized_fixtures(manifest: Path, record: Path, output: Path, package_sha: str,
                        expected_record_sha: str) -> list[tuple[str, Case]]:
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
    if loaded["schema"] != "reviewer-product-cases-v1":
        raise ValueError("Invalid sealed roster schema")
    fixtures = []
    names = set()
    for item in loaded["cases"]:
        case = Case(**item["case"])
        family = item["family"]
        if (not isinstance(family, str) or not family or not re.fullmatch(r"[a-z0-9-]{1,50}", case.name)
                or case.name in names or type(case.budget) is not int or not 5 <= case.budget <= 40
                or case.app not in {"calendar", "sheets", "gmail-draft"}
                or case.outcome not in {"none", "before", "after"}
                or case.edit not in {"", "note", "revenue", "replacement", "output"}
                or case.read not in {"current", "unmarked", "wrong", "unavailable", "known-stale",
                                     "wrong-account", "copied", "copy-detected"}):
            raise ValueError("Invalid or duplicate reviewer assignment")
        names.add(case.name)
        fixtures.append((family, case))
    if not 1 <= len(fixtures) <= 100 or len({family for family, _ in fixtures}) < 4:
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
    args = parser.parse_args()
    package_sha = verify_package()
    if args.verify:
        print(package_sha)
    elif args.synthetic_self_check:
        with TemporaryDirectory(prefix="product-eval-smoke-") as directory:
            report = evaluate([("synthetic", Case("synthetic-edit", goal=CALENDAR, edit="note"))],
                              Path(directory) / "run")
            print(json.dumps(report, indent=2))
    else:
        if not all((args.manifest, args.authorization, args.approval_sha256, args.output)):
            parser.error("Execution requires a sealed manifest, separate approval, its pinned SHA-256 and a new destination")
        fixtures = authorized_fixtures(args.manifest, args.authorization, args.output,
                                       package_sha, args.approval_sha256)
        print(json.dumps(evaluate(fixtures, args.output), indent=2))


if __name__ == "__main__":
    main()
