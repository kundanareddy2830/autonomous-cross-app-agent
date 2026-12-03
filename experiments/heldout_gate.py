"""Read-only frozen input checks and the separate operator authorization gate."""

from importlib.metadata import version
from pathlib import Path
import subprocess
import sys

from backend.state.schemas import Identifier, Schema
from experiments.heldout_cases import ROOT
from experiments.heldout_manifest import (
    DIGEST, SOURCE_PATHS, TARGET, MasterManifest, canonical, checksum, source_hash,
)
from experiments.heldout_validation import require, validate_cases

MANIFEST_SHA256 = "83059f909a12455b3f9834bbbf910728fdf12bc51f27943c769bd58667f7d74b"
PROTOCOL = "heldout-simulator-protocol-v1.0"
SCORING = "pilot-independent-evaluator-v1-with-module13-preservation-and-roster-effect-constraints"
POLICY_VERSIONS = {"P1": "P1-v1", "B5": "B5-v1"}


class ExecutionAuthorization(Schema):
    manifest_sha256: Identifier
    reviewed_revision: Identifier
    independent_review: Identifier
    separate_execution_authorization: Identifier
    authorized_by: Identifier
    results_subdirectory: Identifier
    pair_timeout_seconds: int


def parse_frozen(data: bytes, sidecar: str) -> MasterManifest:
    require(checksum(data) == MANIFEST_SHA256, "frozen master SHA-256 mismatch")
    require(sidecar.split() == [MANIFEST_SHA256, TARGET.name], "frozen manifest sidecar mismatch")
    manifest = MasterManifest.model_validate_json(data)
    require(
        (manifest.version, manifest.protocol, manifest.scoring) == ("heldout-manifest-v1.0", PROTOCOL, SCORING)
        and not manifest.execution_authorized
        and all(manifest.policies.get(key) == value for key, value in POLICY_VERSIONS.items()),
        "incompatible protocol, scoring, policy version or in-tree execution flag",
    )
    provenance = manifest.provenance
    require(provenance["simulator_fixture"] == "seeded-world-default-v1"
            and provenance["predicate_versions"] == {"exists": "builtin-v1", "quarterly_title_v1": "pilot-v1"},
            "incompatible simulator or predicate provenance")
    sources = provenance["source_sha256"]
    require(isinstance(sources, dict) and sources.keys() == set(SOURCE_PATHS), "frozen source inventory mismatch")
    for path, expected in sources.items():
        require(source_hash(path) == expected, f"incompatible frozen source: {path}")
    validate_cases(tuple(row.case for row in manifest.workflows))
    for row in manifest.workflows:
        case = row.case
        require(
            (row.sha256, row.cached_plan_sha256, row.scenario_sha256) == (
                checksum(canonical(case.model_dump(mode="json"))), checksum(canonical(case.plan)),
                checksum(canonical(case.scenario.model_dump(mode="json"))),
            ), f"{case.scenario.id}: frozen workflow fingerprint mismatch",
        )
    return manifest


def load_frozen() -> MasterManifest:
    return parse_frozen(TARGET.read_bytes(), DIGEST.read_text(encoding="ascii"))


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, timeout=15, text=True, capture_output=True,
    ).stdout.strip()


def execution_config(manifest: MasterManifest, authorization_path: Path | None, directory: Path, seconds: int) -> dict:
    require(authorization_path is not None,
            "held-out execution requires a separate authorization record after independent launcher review")
    authorization = ExecutionAuthorization.model_validate_json(authorization_path.read_bytes())
    revision = _git("rev-parse", "HEAD")
    require(not _git("status", "--porcelain", "--untracked-files=all"), "execution requires a clean source checkout")
    require(authorization.reviewed_revision == revision and authorization.manifest_sha256 == MANIFEST_SHA256,
            "authorization does not name this reviewed revision and frozen manifest")
    require(authorization.independent_review != authorization.separate_execution_authorization,
            "independent review and execution authorization must be distinct records")
    require(authorization.results_subdirectory == directory.relative_to(ROOT / "results").as_posix(),
            "authorization does not name this results directory")
    require(1 <= seconds <= 600 and authorization.pair_timeout_seconds == seconds,
            "pair time limit must match authorization and be between 1 and 600 seconds")
    require(sys.version_info[:2] == (3, 13), "execution requires the frozen Python 3.13 environment")
    installed = {}
    for pin in manifest.provenance["dependencies"]:
        name, expected = pin.split("==", 1)
        installed[name] = version(name)
        require(installed[name] == expected, f"dependency version mismatch: {name}")
    return {
        "source_revision": revision, "manifest_sha256": MANIFEST_SHA256, "python": sys.version,
        "dependencies": installed, "policy_versions": POLICY_VERSIONS, "protocol": manifest.protocol,
        "scoring": manifest.scoring, "pair_timeout_seconds": seconds,
        "authorization": authorization.model_dump(mode="json"),
    }
