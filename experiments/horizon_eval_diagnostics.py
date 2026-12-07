"""Public authored checks. These replay existing development tasks only."""

from copy import deepcopy

from backend.product.horizon_catalog import CATALOG, SOURCES, validate
from experiments.horizon_eval_contract import Assignment, VERSION


def diagnostic(name, family="reporting", *, fault=None, budget=400):
    tasks = validate(CATALOG[family])
    sources = deepcopy({origin: SOURCES[origin] for task in tasks for origin, _ in task.bindings.values()
                        if origin.startswith("drive:")})
    known = dict(sources)
    grants, stages, level = {}, [], {}
    for t in tasks:
        payload = {"label": t.label, **{key: known[origin][field] for key, (origin, field) in t.bindings.items()}}
        known[t.id] = grants[t.id] = payload
        rank = 1 + max((level[parent] for parent in t.needs), default=-1)
        level[t.id] = rank
        if rank == len(stages):
            stages.append([])
        stages[rank].append(t.id)
    return Assignment.model_validate({
        "version": VERSION, "classification": "development-synthetic", "id": "dev-" + name,
        "family": family, "task_count": len(tasks), "seed": 0, "budget": budget, "sources": sources,
        "tasks": [{"id": t.id, "app": t.app, "label": t.label,
                   "bindings": {key: {"origin": origin, "field": field}
                                for key, (origin, field) in t.bindings.items()}} for t in tasks],
        "grants": grants, "approval_stages": stages, "goals": deepcopy(grants),
        "faults": [] if fault is None else fault if isinstance(fault, list) else [fault],
    })


def diagnostics():
    cases = [diagnostic("clean")]
    cases.append(diagnostic("before-dispatch", fault={"kind": "before-dispatch", "task": "actuals"}))
    cases.append(diagnostic("two-interruptions", "onboarding", fault=[
        {"kind": "interrupted", "task": "roster"}, {"kind": "interrupted", "task": "first-week"},
    ]))
    for kind in ("before-commit", "after-commit", "interrupted", "missing-witness", "conflicting-witness"):
        cases.append(diagnostic(kind, "onboarding", fault={"kind": kind, "task": "roster"}))
    cases.append(diagnostic("relevant-edit", fault={"kind": "relevant-edit", "task": "actuals",
                                                   "source": "drive:report", "patch": {"revenue": 43000}}))
    cases.append(diagnostic("unrelated-edit", fault={"kind": "unrelated-edit", "task": "actuals",
                                                     "source": "drive:report", "patch": {"note": "Changed note"}}))
    cases.append(diagnostic("budget", budget=3))
    return cases
