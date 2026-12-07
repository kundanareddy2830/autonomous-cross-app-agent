"""Separate schema for a reviewer-sealed horizon study."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from typing import Literal

from pydantic import Field

from experiments.horizon_eval_contract import Assignment, Contract, MATRIX, PACKAGE_FILES, canonical, fingerprint

VERSION = "horizon-final-v1"
PACKAGE = "benchmarks/manifests/horizon-final-v1.json"
PROTOCOL = "docs/HORIZON_FINAL_STUDY.md"
HASH = r"^[a-f0-9]{64}$"
REVISION = r"^[a-f0-9]{40}$"
PREVIOUS_PACKAGE = "03b9c5be499441872c9d05e28c83f954dc2d566308d8095acbe63d7c5e0e3a63"


class SealedAssignment(Assignment):
    classification: Literal["reviewer-sealed"]
    id: str = Field(pattern=r"^sealed-[a-z0-9-]{1,50}$")


class Entry(Contract):
    assignment: SealedAssignment
    sha256: str = Field(pattern=HASH)


class Roster(Contract):
    version: Literal["horizon-final-v1"]
    classification: Literal["reviewer-sealed"]
    revision: str = Field(pattern=REVISION)
    package_sha256: str = Field(pattern=HASH)
    sealed_at: str
    design: Literal["descriptive-16", "replicated-32", "counterbalanced-64"]
    assignments: list[Entry] = Field(min_length=16, max_length=64)


class Authorization(Contract):
    version: Literal["horizon-final-v1"]
    permission: Literal["execute-independent-study-once"]
    revision: str = Field(pattern=REVISION)
    package_sha256: str = Field(pattern=HASH)
    roster_sha256: str = Field(pattern=HASH)
    roster_path: str
    output_path: str
    freeze_reference: str = Field(min_length=5, max_length=500)
    owner_reference: str = Field(min_length=5, max_length=500)
    custody_reference: str = Field(min_length=5, max_length=500)
    frozen_at: str
    sealed_at: str
    authorized_at: str
    expires_at: str


def parse(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON member")
        return result
    return json.loads(raw, object_pairs_hook=unique)


def read_bounded(path, size):
    with path.open("rb") as stream:
        raw = stream.read(size + 1)
    if len(raw) > size:
        raise ValueError("File exceeds its size limit")
    return raw


def digest(raw):
    return sha256(raw).hexdigest()


def utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("Expected an explicit UTC timestamp")
    return stamp


def package(root):
    paths = (*PACKAGE_FILES, "experiments/horizon_final_contract.py", "experiments/horizon_final_study.py",
             PROTOCOL, "benchmarks/manifests/horizon-eval-dev-v2.json")
    hashes = {path: digest((root / path).read_bytes().replace(b"\r\n", b"\n")) for path in paths}
    body = {"version": VERSION, "accepted_evaluator_base": "e9af9b8a07a294201a3c5dca316facc5f804302d",
            "accepted_development_package_sha256": PREVIOUS_PACKAGE,
            "protocol_sha256": hashes[PROTOCOL], "normalization": "CRLF to LF", "files": hashes}
    return {"body": body, "sha256": fingerprint(body)}


def verify_package(root):
    expected = package(root)
    if parse((root / PACKAGE).read_bytes()) != expected:
        raise ValueError("Final package fingerprint differs")
    return expected


def external(path, root):
    if not path.is_absolute():
        raise ValueError("Use absolute reviewer-controlled paths")
    resolved = path.resolve()
    if resolved.is_relative_to(root.resolve()):
        raise ValueError("Study files must be outside the implementation checkout")
    return resolved


def clean_revision(root):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Expected a clean reviewed checkout")
    return git("rev-parse", "HEAD")


def authorize(root, path, expected_hash, *, now, audit=False):
    """Check the independently communicated record before accessing the roster."""
    raw = read_bounded(external(path, root), 16384)
    if digest(raw) != expected_hash:
        raise ValueError("Authorization SHA-256 differs")
    grant = Authorization.model_validate(parse(raw))
    frozen, sealed, authorized, expires = map(utc, (grant.frozen_at, grant.sealed_at, grant.authorized_at, grant.expires_at))
    if not frozen < sealed < authorized <= now or not authorized < expires or (not audit and now >= expires):
        raise ValueError("Freeze, seal, and authorization chronology or expiry differs")
    references = {ref.strip() for ref in (grant.freeze_reference, grant.owner_reference, grant.custody_reference)}
    if len(references) != 3 or "" in references:
        raise ValueError("Distinct freeze, authenticated owner approval and reviewer custody references are required")
    if grant.revision != clean_revision(root) or grant.package_sha256 != verify_package(root)["sha256"]:
        raise ValueError("Exact Git revision or package binding differs")
    roster, output = (external(Path(name), root) for name in (grant.roster_path, grant.output_path))
    if roster == output or roster.is_relative_to(output) or (not audit and output.exists()):
        raise ValueError("Expected separate sealed roster and fresh output directory")
    return grant, roster, output


def load_roster(path, grant):
    raw = read_bounded(path, 8 * 1024 * 1024)
    if digest(raw) != grant.roster_sha256:
        raise ValueError("Roster SHA-256 differs")
    roster = Roster.model_validate(parse(raw))
    if (roster.revision, roster.package_sha256, roster.sealed_at) != (grant.revision, grant.package_sha256, grant.sealed_at):
        raise ValueError("Roster is not bound to this freeze")
    cases = [entry.assignment for entry in roster.assignments]
    replicates = {"descriptive-16": 1, "replicated-32": 2, "counterbalanced-64": 4}[roster.design]
    counts = Counter((case.family, case.task_count) for case in cases)
    if (counts != {(cell["family"], cell["tasks"]): replicates for cell in MATRIX}
            or len({case.id for case in cases}) != len(cases)
            or any(entry.sha256 != fingerprint(entry.assignment.model_dump()) for entry in roster.assignments)):
        raise ValueError("Roster cell, identity or assignment fingerprint differs")
    structural = {fingerprint(case.model_dump(exclude={"id", "seed"})) for case in cases}
    if len(structural) != len(cases):
        raise ValueError("Roster repeats an assignment under a different ID or seed")
    return roster
