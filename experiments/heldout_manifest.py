"""Serialize and check the frozen manifest. There is no launch command."""

import argparse
import hashlib
import json
from pathlib import Path

from pydantic import JsonValue

from backend.state.schemas import Schema
from experiments.heldout_cases import ROOT, HeldOutCase, build_cases
from experiments.heldout_validation import require, validate_cases

TARGET = ROOT / "benchmarks/manifests/heldout-v1.json"
DIGEST = TARGET.with_suffix(".sha256")
SOURCE_PATHS = (
    "backend/agent/dependencies.py",
    "backend/agent/execution.py",
    "backend/agent/plans.py",
    "backend/environments/simulated/catalog.py",
    "backend/environments/simulated/runtime.py",
    "backend/environments/simulated/world.py",
    "backend/ppae/recovery.py",
    "backend/ppae/validity.py",
    "backend/state/records.py",
    "backend/state/schemas.py",
    "backend/state/store.py",
    "backend/tools/registry.py",
    "backend/verification/checks.py",
    "backend/verification/runtime.py",
    "baselines/controllers.py",
    "baselines/paired.py",
    "benchmarks/evaluator.py",
    "benchmarks/runner.py",
    "benchmarks/scenarios.py",
    "docs/HELD_OUT_PROTOCOL.md",
    "docs/HELD_OUT_ROSTER.md",
    "experiments/development_cases.py",
    "experiments/heldout_cases.py",
    "experiments/heldout_manifest.py",
    "experiments/heldout_validation.py",
    "pyproject.toml",
    "requirements.lock",
)


def checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: JsonValue) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def source_hash(path: str) -> str:
    # Normalize Git checkout line endings so the same revision hashes on Windows and Linux.
    return checksum((ROOT / path).read_text(encoding="utf-8").encode("utf-8"))


class FrozenWorkflow(Schema):
    case: HeldOutCase
    sha256: str
    cached_plan_sha256: str
    scenario_sha256: str


class MasterManifest(Schema):
    version: str
    protocol: str
    scoring: str
    execution_authorized: bool
    provenance: dict[str, JsonValue]
    policies: dict[str, str]
    workflows: tuple[FrozenWorkflow, ...]


def compile_manifest() -> MasterManifest:
    cases = build_cases()
    validate_cases(cases)
    return MasterManifest(
        version="heldout-manifest-v1.0",
        protocol="heldout-simulator-protocol-v1.0",
        scoring="pilot-independent-evaluator-v1-with-module13-preservation-and-roster-effect-constraints",
        execution_authorized=False,
        provenance={
            "planner": "manual-cached-validated-fixtures-v1",
            "model": None, "live_tokens": None, "calibration": None,
            "python": ">=3.13,<3.14",
            "reference_python": "3.13.2",
            "ci_os": "windows-latest",
            "dependencies": (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines(),
            "source_sha256": {path: source_hash(path) for path in SOURCE_PATHS},
            "simulator_fixture": "seeded-world-default-v1",
            "predicate_versions": {"exists": "builtin-v1", "quarterly_title_v1": "pilot-v1"},
            "controller_context": ["workflow_id", "executor", "runtime", "store", "verifier", "registry"],
        },
        policies={
            "B1": "unavailable", "B2": "B2-v1", "B3": "B3-v1", "B4": "B4-v1",
            "B5": "B5-v1", "P1": "P1-v1",
        },
        workflows=tuple(FrozenWorkflow(
            case=case, sha256=checksum(canonical(case.model_dump(mode="json"))),
            cached_plan_sha256=checksum(canonical(case.plan)),
            scenario_sha256=checksum(canonical(case.scenario.model_dump(mode="json"))),
        ) for case in cases),
    )


def serialize(manifest: MasterManifest) -> bytes:
    return (json.dumps(manifest.model_dump(mode="json"), ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("ascii")


def check_manifest(data: bytes, overall_sha256: str) -> MasterManifest:
    require(checksum(data) == overall_sha256, "master SHA-256 mismatch")
    manifest = MasterManifest.model_validate_json(data)
    require(not manifest.execution_authorized, "static validation cannot authorize execution")
    validate_cases(tuple(row.case for row in manifest.workflows))
    for row in manifest.workflows:
        require(row.sha256 == checksum(canonical(row.case.model_dump(mode="json")))
                and row.cached_plan_sha256 == checksum(canonical(row.case.plan))
                and row.scenario_sha256 == checksum(canonical(row.case.scenario.model_dump(mode="json"))),
                f"{row.case.scenario.id}: workflow fingerprint mismatch")
    require(data == serialize(compile_manifest()), "manifest differs from the frozen authored revision")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write the deterministic source artifact and sidecar.")
    options = parser.parse_args()
    if options.write:
        data = serialize(compile_manifest())
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        TARGET.write_bytes(data)
        DIGEST.write_bytes(f"{checksum(data)}  {TARGET.name}\n".encode("ascii"))
    data = TARGET.read_bytes()
    digest, filename = DIGEST.read_text(encoding="ascii").split()
    require(filename == TARGET.name, "sidecar names the wrong manifest")
    manifest = check_manifest(data, digest)
    print(f"{len(manifest.workflows)} static cases, SHA-256 {digest}, execution authorized: false")


if __name__ == "__main__":
    main()
