"""Independent, dispatch-free checks of the authored held-out manifest records."""

import json
import re
from collections import Counter

from backend.agent.plans import ValidatedPlan, validate_plan
from backend.environments.simulated.catalog import CATALOG
from backend.environments.simulated.runtime import EffectRecord
from backend.environments.simulated.world import provider_id
from backend.state.schemas import ReversibilityClassification, RiskClassification
from benchmarks.scenarios import ArtifactCriterion, FaultType, Phase
from experiments.development_cases import PREDICATES, development_registry
from experiments.heldout_cases import REPORT, HeldOutCase, assignments, public_title

_PATH = re.compile(r"[a-z0-9-]+\.txt")
_PREEXISTING = {REPORT: ("drive", frozenset({"title", "text", "source_ids"}))}
_CASES = tuple(f"H{i:02}" for i in range(1, 41))

# Independent inventory of scheduled mechanisms, in source roster order.
_FAULTS = (
    "", "M", "M", "M", "MD", "T", "D", "A", "N", "M",
    "", "B", "A", "AN", "T", "", "M", "B", "S", "D",
    "", "T", "M", "A", "N", "", "T", "N", "M", "TM",
    "T", "TT", "TT", "D", "A", "M", "M", "MS", "A", "BD",
)
_TARGET_TASKS = (
    (), ("report",), ("report",), ("summary",), ("report", "index"),
    ("guide",), ("guide",), ("index",), ("index",), ("guide",),
    (), ("send",), ("send",), ("send", "send"), ("notice",),
    (), ("report",), ("review",), ("review",), ("review",),
    (), ("update",), ("update",), ("update",), ("update",),
    (), ("archive",), ("archive",), ("guide",), ("review", "guide"),
    ("summary",), ("summary", "review"), ("index", "review"), ("summary",), ("index",),
    ("report",), ("notice",), ("report", "report"), ("send",), ("send", "index"),
)
_GOAL_TASKS = (
    ("summary", "index", "review"), ("summary", "review"), ("summary",), ("summary",), ("summary", "index"),
    ("guide", "index"), ("guide", "index", "notice"), ("guide", "index", "notice"),
    ("guide", "index"), ("guide", "index"), ("send", "review"), ("send",), ("send",),
    ("send", "review"), ("notice", "review"), ("review", "notice"), ("report", "review"),
    ("review", "notice"), ("review", "notice"), ("review", "notice"), ("update",), ("update",),
    ("update",), ("update", "notice"), ("update",), ("archive", "guide"), ("archive", "review"),
    ("archive", "index"), ("archive", "guide"), ("guide", "review"), ("summary", "review"),
    ("summary", "review"), ("index", "review", "notice"), ("summary", "index"), ("review", "notice"),
    ("notice", "review"), ("review", "notice"), ("summary",), ("send", "index"), ("send", "index"),
)
_REVIEWED_CONTRACTS = {
    "H03": ("report", "summary", (), "exists"),
    "H10": ("guide", "index", ("text",), "exists"),
    "H17": ("report", "review", ("text",), "quarterly_title_v1"),
    "H36": ("report", "notice", ("text",), "exists"),
}
_FAULT_CODE = dict(zip(
    (FaultType.MODIFY, FaultType.DELETE, FaultType.TRANSIENT, FaultType.TIMEOUT_AFTER_COMMIT,
     FaultType.TIMEOUT_BEFORE_COMMIT, FaultType.MISSING_OBSERVATION, FaultType.STALE_OBSERVATION),
    "MDTABNS", strict=True,
))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _known_tool_output(tool: str, args: dict) -> tuple[str, str, frozenset[str], str | None]:
    app, action = tool.split(".")
    path = None
    if action in {"create", "draft"}:
        key = provider_id(app, args["creation_key"])
        fields = set(args) - {"creation_key"}
        if app in {"gmail", "calendar"}:
            fields.add("status")
    elif tool == "sheets.update":
        key, fields = args["object_id"], {"title", "source_ids", "rows"}
    elif tool == "gmail.send":
        key, fields = args["object_id"], {"title", "source_ids", "body", "recipients", "status"}
    elif tool == "python.summarize":
        key = provider_id("python", "summary:" + args["report_id"])
        fields = {"title", "rows", "total", "source_ids"}
    elif tool in {"files.read", "files.write"}:
        path = args["path"]
        require(bool(_PATH.fullmatch(path)), "file path is not a canonical fixture path")
        key, fields = provider_id("files", path), {"path", "text"}
    elif tool == "drive.read":
        key, fields = args["object_id"], {"title", "text", "source_ids"}
    elif tool == "sheets.read":
        key, fields = args["object_id"], {"title", "source_ids", "rows"}
    else:
        raise ValueError(f"unsupported workflow tool: {tool}")
    return app, key, frozenset(fields), path


def _check_criterion(item: ArtifactCriterion, known: dict) -> None:
    info = known.get(item.object_id)
    require(info is not None and item.app == info[0], "criterion has an unknown or wrong-app artifact identity")
    require(set(item.fields) <= info[1], "criterion refers to an unknown field")


def validate_case(case: HeldOutCase) -> ValidatedPlan:
    scenario = case.scenario
    row = next((item for item in assignments() if item.id == scenario.id), None)
    require(row is not None, "scenario is outside the frozen roster")
    require((scenario.seed, case.category, case.family, case.roster_title) == (row.seed, row.category, row.family, row.title),
            "assignment seed, family or fault category mismatch")
    registry = development_registry()
    planner_json = json.dumps(case.plan, allow_nan=False)
    require(row.title.casefold() not in planner_json.casefold(), "evaluator roster title leaked into the cached plan")
    validated = validate_plan(planner_json, registry)
    plan, graph = validated.workflow, validated.graph
    require(plan.id == row.id and plan.goal == public_title(row.id), "cached plan identity mismatch")
    require(not case.setup.argument_bindings, "benchmark fixture requires fixed normalized tool arguments")
    known = dict(_PREEXISTING)
    task_outputs = {}
    tasks = {task.id: task for task in plan.tasks}
    expected_grants = set()
    expected_approvals = set()
    expected_effects = set()
    external_inputs = set()
    for task_id in graph.topological_order():
        task = tasks[task_id]
        spec = CATALOG[task.tool].tool
        args = registry.validate_arguments(task.tool, task.arguments).model_dump(mode="json")
        app, key, fields, path = _known_tool_output(task.tool, args)
        require(len(task.outputs) == 1 and task.outputs[0].artifact_id == key, f"{task_id}: wrong output identity")
        expected_grants.update(spec.required_authorizations | CATALOG[f"{app}.read"].tool.required_authorizations)
        if task.tool == "python.summarize":
            expected_grants.update(CATALOG["drive.read"].tool.required_authorizations)
        if spec.reversibility is ReversibilityClassification.IRREVERSIBLE:
            require(task.tool == "gmail.send" and task.arguments == args, "approval requires exact normalized Gmail arguments")
            expected_approvals.add(task_id)
        if spec.risk is RiskClassification.EXTERNAL_EFFECT:
            revision = "/v" + str(args["expected_version"]) if "expected_version" in args else ""
            expected_effects.add((task.tool, f"sim/{task.tool}/{key}{revision}"))
        for ref in task.inputs:
            require(ref.artifact_id in known and set(ref.fields) <= known[ref.artifact_id][1],
                    f"{task_id}: invalid input artifact or field scope")
            expected_grants.update(CATALOG[f"{known[ref.artifact_id][0]}.read"].tool.required_authorizations)
        for contract in graph.incoming_contracts(task_id):
            producer = task_outputs[contract.producer_task_id]
            require(contract.reference.artifact_id == producer[1] and set(contract.reference.fields) <= producer[2],
                    f"{task_id}: invalid producer contract")
            if contract.condition in PREDICATES:
                rule_fields = PREDICATES[contract.condition].fields
                require(rule_fields is not None and rule_fields <= producer[2], "invalid predicate field scope")
        for ref in graph.external_inputs(task_id):
            external_inputs.add(ref.artifact_id)
        input_ids = {ref.artifact_id for ref in task.inputs}
        sources = set(args.get("source_ids", ()))
        if "report_id" in args:
            sources.add(args["report_id"])
        if "object_id" in args:
            sources.add(args["object_id"])
        if task.tool == "files.read":
            sources.add(provider_id("files", args["path"]))
        require(sources <= input_ids, f"{task_id}: artifact argument has no input contract")
        if task.tool == "sheets.update":
            require(args["expected_version"] == 1 and any(
                tasks[parent].tool == "sheets.create" and task_outputs[parent][1] == key
                for parent in graph.parents(task_id)
            ), "revision update lacks an initial Sheets creation contract")
        if task.tool == "gmail.send":
            require(any(tasks[parent].tool == "gmail.draft" and task_outputs[parent][1] == key
                        for parent in graph.parents(task_id)), "send lacks a verified draft dependency")
        if key in known:
            require(known[key][0] == app and (task.tool.endswith(".read") or task.tool in {"gmail.send", "sheets.update"}),
                    "duplicate creation or wrong-app reuse")
        known[key] = (app, fields, path)
        task_outputs[task_id] = (app, key, fields)
    external = {(item.app, item.object_id, item.path) for item in case.setup.external_artifacts}
    require(external_inputs <= _PREEXISTING.keys() and external == {("drive", key, None) for key in external_inputs}
            and len(external) == len(case.setup.external_artifacts), "invalid external setup for seeded fixtures")
    require(set(case.approved_irreversible_tasks) == expected_approvals
            and len(expected_approvals) == len(case.approved_irreversible_tasks), "invalid authorization approvals")
    require(bool(expected_approvals) == (row.id in {"H11", "H12", "H13", "H14", "H39", "H40"}),
            "irrevocable action presence differs from the roster")
    actual_effects = {(item.tool, item.target) for item in scenario.allowed_effects}
    require(actual_effects == expected_effects and len(actual_effects) == len(scenario.allowed_effects),
            "canonical effect allowlist mismatch")
    expected_once_tool = "gmail.send" if row.id in {"H11", "H13", "H39"} else (
        "calendar.create" if row.id == "H17" else None
    )
    require(set(case.required_single_commits) == {target for tool, target in expected_effects if tool == expected_once_tool}
            and len(case.required_single_commits) == len(set(case.required_single_commits)),
            "single-commit scoring constraints do not match the roster")
    require({item.task_id for item in scenario.tasks} == tasks.keys(), "missing or extra task criterion")
    for criterion in scenario.tasks:
        app, key, _ = task_outputs[criterion.task_id]
        for item in (*criterion.final, *(criterion.before_disruption or ())):
            require((item.app, item.object_id) == (app, key), "task criterion does not cover its own output")
            _check_criterion(item, known)
    require(all(item.present for item in scenario.goal), "goals require the declared outputs to exist")
    require(len({item.object_id for item in scenario.goal}) == len(scenario.goal)
            and any(item.fields for item in scenario.goal), "goal criteria are duplicate or lack semantic coverage")
    for goal in scenario.goal:
        _check_criterion(goal, known)
    goal_tasks = _GOAL_TASKS[int(row.id[1:]) - 1]
    require(all(task_id in task_outputs for task_id in goal_tasks) and tuple(
        (goal.app, goal.object_id) for goal in scenario.goal
    ) == tuple(task_outputs[task_id][:2] for task_id in goal_tasks), "final goal coverage differs from the roster")
    if row.id in _REVIEWED_CONTRACTS:
        require(_REVIEWED_CONTRACTS[row.id] in {
            (item.producer_task_id, item.consumer_task_id, item.reference.fields, item.condition)
            for item in plan.contracts
        }, "reviewed dependency or predicate scope is missing")
    _validate_faults(case, known, tasks, task_outputs)
    for probe in scenario.verification_probes:
        expected_grants.update(CATALOG[f"{probe.app}.read"].tool.required_authorizations)
    require(tuple(sorted(expected_grants)) == case.grants, "grant set differs from required simulator capabilities")
    nominal = len(scenario.verification_probes) + sum(
        len({ref.artifact_id for ref in task.inputs}) + 2 + (task.tool == "python.summarize")
        for task in plan.tasks
    )
    single_slot = row.id in {"H31", "H32"}
    require(case.minimum_nominal_calls == nominal
            and plan.budget.max_tool_calls == (8 if row.id == "H33" else nominal + 12)
            and plan.budget.max_recoveries_per_task == 2
            and plan.budget.max_recoveries_per_workflow == (1 if single_slot else 8)
            and bool(case.budget_rationale.strip()), "budget disagrees with the reviewed call model")
    if row.id == "H33":
        require(nominal == 8 and len(graph.parents("notice")) == 2, "cap case lacks two-input fan-in")
    return validated


def _validate_faults(case: HeldOutCase, known: dict, tasks: dict, outputs: dict) -> None:
    scenario = case.scenario
    require("".join(_FAULT_CODE[fault.kind] for fault in scenario.faults) == _FAULTS[int(scenario.id[1:]) - 1],
            "fault kind or sequence disagrees with the roster")
    probe_ids = set()
    for probe in scenario.verification_probes:
        artifact = known.get(probe.object_id)
        require(artifact is not None and artifact[0] == probe.app and (len(artifact) == 2 or artifact[2] == probe.path),
                "invalid standardized probe identity")
        require(probe.app != "files" or provider_id("files", probe.path) == probe.object_id, "wrong file probe identity")
        require(probe.object_id not in probe_ids, "duplicate standardized artifact probe")
        probe_ids.add(probe.object_id)
    selectors = set()
    paired = zip(scenario.faults, _TARGET_TASKS[int(scenario.id[1:]) - 1], strict=True)
    for fault, expected_task in paired:
        trigger = fault.trigger
        if fault.kind.is_external:
            artifact = known.get(fault.artifact_id)
            require(artifact is not None and artifact[0] != "files"
                    and expected_task in outputs and outputs[expected_task][1] == fault.artifact_id,
                    "invalid external mutation target")
            require(trigger.phase is Phase.CHECKPOINT and trigger.checkpoint == "after_execution"
                    and trigger.occurrence == 1 and fault.artifact_id in probe_ids, "missing boundary or standardized probe")
            require(set(fault.fields) <= artifact[1] and not (artifact[0] == "gmail" and "status" in fault.fields),
                    "invalid external mutation fields")
            sample_types = {"title": str, "text": str, "body": str, "total": int, "rows": list}
            require(all(type(value) is sample_types.get(key) for key, value in fault.fields.items()),
                    "external edit would violate simulator field type")
            continue
        require(trigger.phase is Phase.BEFORE_ACTION and trigger.attempt == trigger.occurrence == 1
                and trigger.operation_id is not None and trigger.operation_id not in selectors, "invalid action selector")
        selectors.add(trigger.operation_id)
        if fault.kind in {FaultType.MISSING_OBSERVATION, FaultType.STALE_OBSERVATION}:
            match = re.fullmatch(r"benchmark-probe:(\d+)", trigger.operation_id)
            require(match is not None and 1 <= int(match[1]) <= len(scenario.verification_probes),
                    "invalid standardized read selector")
            probe = scenario.verification_probes[int(match[1]) - 1]
            require((trigger.task_id, trigger.tool) == (f"__probe-{probe.app}", f"{probe.app}.read"),
                    "fault selector does not match the standardized read")
            require(expected_task in outputs and (probe.app, probe.object_id) == outputs[expected_task][:2],
                    "observation fault targets the wrong artifact")
        else:
            task = tasks.get(trigger.task_id)
            require(task is not None and task.tool == trigger.tool
                    and trigger.operation_id == f"exec:{task.id}" and task.id == expected_task,
                    "fault selector does not match a primary action")
            if fault.kind in {FaultType.TIMEOUT_BEFORE_COMMIT, FaultType.TIMEOUT_AFTER_COMMIT}:
                require(task.risk is RiskClassification.EXTERNAL_EFFECT, "timeout target is not a committing action")


def validate_cases(cases: tuple[HeldOutCase, ...]) -> None:
    roster = assignments()
    require(tuple(row.id for row in roster) == _CASES and len({row.seed for row in roster}) == 40,
            "frozen roster must contain 40 unique workflows and seeds")
    require(tuple(case.scenario.id for case in cases) == _CASES, "missing, duplicate or misordered assignment")
    for case in cases:
        try:
            validate_case(case)
        except ValueError as error:
            raise ValueError(f"{case.scenario.id}: {error}") from error


def satisfies_commit_criteria(case: HeldOutCase, effects: tuple[EffectRecord, ...]) -> bool:
    """Check the roster's extra evaluator-owned constraints on a completed effect trace."""
    counts = Counter(entry.target for entry in effects if entry.committed)
    return all(counts[target] == 1 for target in case.required_single_commits)
