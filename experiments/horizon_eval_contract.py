"""Versioned offline contract for synthetic horizon evaluator diagnostics."""

from hashlib import sha256
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from backend.product.horizon_catalog import Task, graph_metrics, validate

VERSION = "horizon-eval-v2"
FAMILIES = ("reporting", "onboarding", "inventory", "coordination")
SIZES = (3, 6, 12, 20)
MATRIX = tuple({"family": family, "tasks": count} for family in FAMILIES for count in SIZES)
POLICIES = {
    "ppae": {"scope": "field", "sheets_evidence": "operation-bound"},
    "field-aware-reference": {"scope": "field", "sheets_evidence": "operation-bound"},
    "whole-artifact": {"scope": "whole", "sheets_evidence": "operation-bound"},
    "ordinary-readback": {"scope": "field", "sheets_evidence": "content-and-acknowledgment"},
}
PROVIDER = {"version": "sqlite-create-once-v1", "targets": "run-scoped-task-id",
            "other_apps": "native-simulator-operation-id", "real_effects": False,
            "fault_clock": "logical-dispatch-boundaries", "charges": ["verification", "mutation"]}
PACKAGE_FILES = (
    "backend/product/atomic_local.py", "backend/product/commit_witness.py",
    "backend/product/horizon_catalog.py", "backend/product/horizon_runtime.py",
    "backend/product/local.py", "backend/product/provider.py", "backend/product/recovery.py",
    "backend/product/runtime.py", "experiments/horizon_eval_contract.py",
    "experiments/horizon_eval_diagnostics.py", "experiments/horizon_eval_scoring.py",
    "experiments/horizon_evaluator.py", "requirements.lock", "docs/HORIZON_EVALUATOR_PROTOCOL.md",
)
PACKAGE_PATH = "benchmarks/manifests/horizon-eval-dev-v2.json"
Fields = dict[str, StrictStr | StrictInt]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Binding(Contract):
    origin: str
    field: str


class Node(Contract):
    id: str
    app: Literal["sheets", "calendar", "drive", "gmail-draft"]
    label: str = Field(min_length=1, max_length=100)
    bindings: dict[str, Binding] = Field(min_length=1, max_length=12)


class Fault(Contract):
    kind: Literal["before-dispatch", "before-commit", "after-commit", "interrupted", "relevant-edit",
                  "unrelated-edit", "missing-witness", "conflicting-witness"]
    task: str
    source: str | None = None
    patch: Fields = Field(default_factory=dict)


class Assignment(Contract):
    version: Literal["horizon-eval-v2"]
    classification: Literal["development-synthetic"]
    id: str = Field(pattern=r"^dev-[a-z0-9-]{1,50}$")
    family: Literal["reporting", "onboarding", "inventory", "coordination"]
    task_count: Literal[3, 6, 12, 20]
    seed: int = Field(ge=0, le=2**31 - 1)
    budget: int = Field(ge=1, le=400)
    tasks: list[Node] = Field(min_length=3, max_length=20)
    sources: dict[str, Fields] = Field(min_length=1, max_length=20)
    grants: dict[str, Fields]
    approval_stages: list[list[str]]
    goals: dict[str, Fields]
    faults: list[Fault] = Field(default_factory=list, max_length=20)

    def catalog(self) -> tuple[Task, ...]:
        return validate(tuple(Task(n.id, n.app, n.label, {k: (b.origin, b.field) for k, b in n.bindings.items()})
                              for n in self.tasks), self.sources)

    @model_validator(mode="after")
    def check_contract(self):
        tasks = self.catalog()
        ids = {t.id for t in tasks}
        if len(tasks) != self.task_count or set(self.grants) != ids or not self.goals or not self.goals.keys() <= ids:
            raise ValueError("Task count, exact grants or goal coverage differs")
        if any(not re.fullmatch(r"drive:[a-z0-9-]+", src) for src in self.sources):
            raise ValueError("Invalid source identity")
        if any(not stage for stage in self.approval_stages):
            raise ValueError("Empty approval stage")
        ranks = {name: rank for rank, stage in enumerate(self.approval_stages) for name in stage}
        if ranks.keys() != ids or sum(map(len, self.approval_stages)) != len(ids):
            raise ValueError("Approval stages must cover each task exactly once")
        expected = dict(self.sources)
        for t in tasks:
            if any(ranks[dep] >= ranks[t.id] for dep in t.needs):
                raise ValueError("Approval stage precedes a required producer")
            payload = {"label": t.label, **{key: expected[origin][field] for key, (origin, field) in t.bindings.items()}}
            if self.grants[t.id] != payload:
                raise ValueError("Grant differs from the exact initial derived payload")
            expected[t.id] = payload
            criteria = self.goals.get(t.id)
            if criteria is not None and (not criteria or not criteria.keys() <= payload.keys()):
                raise ValueError("Invalid independent goal fields")
        used_fields = {(b.origin, b.field) for n in self.tasks for b in n.bindings.values()}
        if len({f.task for f in self.faults}) != len(self.faults):
            raise ValueError("Use at most one fault per focal mutation")
        for fault in self.faults:
            node = next((t for t in tasks if t.id == fault.task), None)
            if node is None:
                raise ValueError("Invalid fault target")
            if fault.kind in {"missing-witness", "conflicting-witness"} and node.app != "sheets":
                raise ValueError("Only Sheets exposes a witness in the fixture")
            if fault.kind in {"relevant-edit", "unrelated-edit"}:
                source = self.sources.get(fault.source, {})
                if (not fault.patch or not fault.patch.keys() <= source.keys()
                        or any(source[key] == value for key, value in fault.patch.items())
                        or any(((fault.source, key) in used_fields) != (fault.kind == "relevant-edit")
                               for key in fault.patch)):
                    raise ValueError("Source edit does not match its declared relevance")
            elif fault.source is not None or fault.patch:
                raise ValueError("Unexpected source edit metadata")
        return self


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def fingerprint(value) -> str:
    return sha256(canonical(value)).hexdigest()


def manifest(assignments: list[Assignment]) -> dict:
    if not assignments or len({a.id for a in assignments}) != len(assignments):
        raise ValueError("Assignments must be nonempty with unique identities")
    def entry(case):
        catalog = case.catalog()
        levels, out = {}, {task.id: 0 for task in catalog}
        for task in catalog:
            levels[task.id] = 1 + max((levels[dep] for dep in task.needs), default=0)
            for dep in task.needs:
                out[dep] += 1
        by_id = {task.id: task for task in catalog}
        return {"body": case.model_dump(), "sha256": fingerprint(case.model_dump()),
                "topology": graph_metrics(catalog),
                "fault_locations": [{"task": f.task, "kind": f.kind, "depth": levels[f.task],
                                     "fan_in": len(by_id[f.task].needs), "fan_out": out[f.task]}
                                    for f in case.faults]}

    body = {"version": VERSION, "classification": "development-synthetic", "design_matrix": MATRIX,
            "provider": PROVIDER, "policies": POLICIES,
            "assignments": [entry(case) for case in assignments]}
    return {"body": body, "sha256": fingerprint(body)}


def verified_manifest(raw: bytes) -> list[Assignment]:
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON member")
        return result

    data = json.loads(raw, object_pairs_hook=unique)
    body = data["body"]
    if fingerprint(body) != data["sha256"] or body["classification"] != "development-synthetic":
        raise ValueError("Manifest integrity or development gate failed")
    cases = [Assignment.model_validate(item["body"]) for item in body["assignments"]]
    if canonical(manifest(cases)) != canonical(data):
        raise ValueError("Assignment fingerprint, topology or version differs")
    return cases


def package(root: Path, cases: list[Assignment]) -> dict:
    body = {"version": VERSION, "classification": "development-only-review-candidate",
            "accepted_product_base": "e671322a16425ae2dc51bfcc96b6040a6daa20e1",
            "newline_normalization": "CRLF to LF",
            "diagnostics_sha256": manifest(cases)["sha256"],
            "files": {path: sha256((root / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                      for path in PACKAGE_FILES}}
    return {"body": body, "sha256": fingerprint(body)}


def verify_package(root: Path, cases: list[Assignment]) -> str:
    expected = package(root, cases)
    if canonical(json.loads((root / PACKAGE_PATH).read_bytes())) != canonical(expected):
        raise ValueError("Development evaluator package differs from its recorded fingerprint")
    return expected["sha256"]
