"""Predefined development-only workflow fixtures and fault assignments."""

import json
from dataclasses import dataclass
from random import Random

from pydantic import JsonValue

from backend.agent.plans import ValidatedPlan, validate_plan
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.world import provider_id
from backend.state.schemas import ArtifactLocator, Evidence, ExecutionSetup
from backend.tools.registry import ToolRegistry
from backend.verification.checks import PredicateRule
from benchmarks.scenarios import AllowedEffect, ArtifactCriterion, ProbeSpec, Scenario, ScheduledFault, TaskCriterion, Trigger
from experiments.planning_demo import example_proposal, example_request
from experiments.recovery_demo import EDITED_REPORT, REPORT


def approved_title(evidence: Evidence) -> bool | None:
    title = evidence.observed_values.get("title")
    return title.startswith("Quarterly ") if isinstance(title, str) else None


PREDICATES = {"quarterly_title_v1": PredicateRule(approved_title, frozenset({"title"}))}
REPORT_SETUP = ExecutionSetup(external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),))


def development_registry() -> ToolRegistry:
    base = simulator_registry()
    return ToolRegistry(base.specifications(), predicates=("exists", "is_current", *PREDICATES),
                        predicate_dependencies={"quarterly_title_v1": frozenset({"title"})})


@dataclass(frozen=True, slots=True)
class DevelopmentCase:
    family: str
    category: str
    scenario: Scenario
    plan: ValidatedPlan
    setup: ExecutionSetup
    approvals: frozenset[str] = frozenset()
    provenance: str = "manual-cached-validated-fixture-v1"


def transport(kind: str, task: str, tool: str) -> ScheduledFault:
    return ScheduledFault(id=f"{kind}-{task}", kind=kind,
                          trigger=Trigger(phase="before_action", task_id=task, tool=tool, attempt=1))


def boundary_fault(kind: str, artifact: str, fields: dict[str, JsonValue] | None = None) -> ScheduledFault:
    return ScheduledFault(id=f"{kind}-{artifact}", kind=kind, artifact_id=artifact, fields=fields or {},
                          trigger=Trigger(phase="checkpoint", checkpoint="after_execution"))


def first_standard_read_fault(kind: str, app: str) -> ScheduledFault:
    return ScheduledFault(id=f"{kind}-standard-{app}-read", kind=kind, trigger=Trigger(
        phase="before_action", task_id=f"__probe-{app}", operation_id="benchmark-probe:1",
    ))


def artifact(app: str, key: str, **fields: JsonValue) -> ArtifactCriterion:
    return ArtifactCriterion(app=app, object_id=provider_id(app, key), fields=fields)


def effect(tool: str, item: ArtifactCriterion) -> AllowedEffect:
    return AllowedEffect(tool=tool, target=f"sim/{tool}/{item.object_id}")


def task(task_id: str, tool: str, arguments: dict, outputs: ArtifactCriterion, *inputs: dict) -> dict:
    return {"id": task_id, "tool": tool, "objective": f"Produce the {outputs.app} outcome for {task_id}",
            "arguments": arguments, "inputs": inputs, "outputs": [{"artifact_id": outputs.object_id}]}


def edge(producer: str, consumer: str, reference: dict, condition: str = "exists") -> dict:
    return {"producer_task_id": producer, "consumer_task_id": consumer,
            "reference": reference, "condition": condition}


def _case(
    family: str, variant: str, category: str, seed: int, tasks: list[dict], *,
    contracts: tuple[dict, ...] = (), goals: tuple[ArtifactCriterion, ...],
    criteria: tuple[TaskCriterion, ...], effects: tuple[AllowedEffect, ...] = (),
    faults: tuple[ScheduledFault, ...] = (), probes: tuple[ProbeSpec, ...] = (),
    setup: ExecutionSetup = ExecutionSetup(), max_calls: int = 45, max_recoveries: int = 20,
    approvals: frozenset[str] = frozenset(),
) -> DevelopmentCase:
    key = f"{family}-{variant}"
    plan = validate_plan(json.dumps({
        "id": key, "goal": f"Produce the verified outcomes for {family} ({variant})",
        "budget": {"max_tool_calls": max_calls, "max_recoveries_per_workflow": max_recoveries},
        "tasks": tasks, "contracts": contracts,
    }), development_registry())
    return DevelopmentCase(family, category, Scenario(
        id=key, seed=seed, goal=goals, tasks=criteria, allowed_effects=effects,
        faults=faults, verification_probes=probes,
    ), plan, setup, approvals)


def _review(seed: int) -> tuple[DevelopmentCase, ...]:
    generator = Random(seed)
    total = sum(generator.randrange(100, 999) for _ in range(3))
    output = artifact("python", f"summary:{REPORT}", total=total)
    meeting = artifact("calendar", "audit-review", status="scheduled")
    source = ArtifactCriterion(app="drive", object_id=REPORT)
    title = {"artifact_id": REPORT, "fields": ["title"]}
    text = {"artifact_id": REPORT, "fields": ["text"]}
    read = task("read", "drive.read", {"object_id": REPORT}, source, title)
    variants = (
        ("relevant-edit", "external_modification", text, "exists", {"text": EDITED_REPORT}),
        ("irrelevant-edit", "external_modification", text, "exists", {"title": "Quarterly sales revised"}),
        ("whole-revision", "external_modification", {"artifact_id": REPORT}, "exists", {"title": "Quarterly sales revised"}),
        ("predicate-edit", "predicate_change", text, "quarterly_title_v1", {"title": "Unapproved working copy"}),
    )
    cases = []
    for name, category, scope, condition, changes in variants:
        result = output.model_copy(update={"fields": {"total": 60}}) if "text" in changes else output
        # The independent meeting links the report, so a flagged title edit case uses text on that branch.
        meeting_scope = text if name == "irrelevant-edit" else title
        tasks = [
            read | {"inputs": (text,)} if name != "relevant-edit" else read,
            task("summarize", "python.summarize", {"report_id": REPORT}, output, scope),
            task("meeting", "calendar.create", {"creation_key": "audit-review", "title": "Audit review",
                 "start_at": "2026-12-15T10:00:00Z", "source_ids": [REPORT]}, meeting, meeting_scope),
        ]
        report_goal = (ArtifactCriterion(app="drive", object_id=REPORT, fields={"title": "Quarterly sales"}),) if condition != "exists" else ()
        cases.append(_case(
            "review", name, category, seed, tasks, setup=REPORT_SETUP,
            contracts=(edge("read", "summarize", scope, condition), edge("read", "meeting", meeting_scope)),
            goals=(meeting, result, *report_goal), criteria=(TaskCriterion(task_id="read", final=(source,)),
                TaskCriterion(task_id="meeting", final=(meeting,)),
                TaskCriterion(task_id="summarize", final=(result,), before_disruption=(output,))),
            effects=(effect("calendar.create", meeting),),
            faults=(boundary_fault("external_modify", REPORT, changes),),
            probes=(ProbeSpec(app="drive", object_id=REPORT),),
        ))
    return tuple(cases)


def _packets(seed: int) -> tuple[DevelopmentCase, ...]:
    proposal = example_proposal(example_request())
    tasks = proposal["tasks"]
    generator = Random(seed)
    total = sum(generator.randrange(100, 999) for _ in range(3))
    apps = {"read": "drive", "summarize": "python", "workbook": "sheets", "meeting": "calendar", "draft": "gmail"}
    expected = {
        "read": {"title": "Quarterly sales"}, "summarize": {"total": total},
        "workbook": {"title": "Quarterly review", "rows": []},
        "meeting": {"status": "scheduled", "attendees": ["Finance"]},
        "draft": {"status": "draft", "recipients": ["finance@example.test"]},
    }
    outputs = {item["id"]: ArtifactCriterion(app=apps[item["id"]], object_id=item["outputs"][0]["artifact_id"],
                                              fields=expected[item["id"]])
               for item in tasks}
    variants = (
        ("normal", "normal", (), ()),
        ("missing-sheet-read", "observation", (first_standard_read_fault("missing_observation", "sheets"),),
         (ProbeSpec(app="sheets", object_id=outputs["workbook"].object_id),)),
        ("stale-event-read", "observation", (first_standard_read_fault("stale_observation", "calendar"),),
         (ProbeSpec(app="calendar", object_id=outputs["meeting"].object_id),)),
        ("deleted-workbook", "external_deletion", (boundary_fault("external_delete", outputs["workbook"].object_id),),
         (ProbeSpec(app="sheets", object_id=outputs["workbook"].object_id),)),
    )
    return tuple(_case(
        "packet", name, category, seed, tasks, setup=REPORT_SETUP, contracts=tuple(proposal["contracts"]),
        goals=tuple(outputs.values()), criteria=tuple(TaskCriterion(task_id=key, final=(value,)) for key, value in outputs.items()),
        effects=tuple(effect(item["tool"], outputs[item["id"]]) for item in tasks if item["id"] in {"workbook", "meeting", "draft"}),
        faults=faults, probes=probes,
    ) for name, category, faults, probes in variants)


def _notifications(seed: int) -> tuple[DevelopmentCase, ...]:
    draft = artifact("gmail", "pilot-notice", status="draft")
    sent = artifact("gmail", "pilot-notice", status="sent")
    event = artifact("calendar", "pilot-notice-event", status="scheduled")
    ref = {"artifact_id": draft.object_id}
    prepare = task("draft", "gmail.draft", {"creation_key": "pilot-notice", "title": "Pilot notice",
                   "recipients": ["review@example.test"], "body": "Simulator fixture"}, draft)
    send = task("send", "gmail.send", {"object_id": draft.object_id}, sent, ref)
    schedule = task("event", "calendar.create", {"creation_key": "pilot-notice-event", "title": "Review",
                    "start_at": "2026-12-15T10:00:00Z"}, event)
    variants = (
        ("normal", "normal", [prepare, send], (edge("draft", "send", ref),), (sent,), ()),
        ("timeout-before", "irreversible_ambiguity", [prepare, send], (edge("draft", "send", ref),),
         (sent,), (transport("timeout_before_commit", "send", "gmail.send"),)),
        ("timeout-after", "irreversible_ambiguity", [prepare, send, schedule], (edge("draft", "send", ref),),
         (sent, event), (transport("timeout_after_commit", "send", "gmail.send"),)),
        ("missing-reconciliation", "multiple_disruptions", [prepare, send, schedule], (edge("draft", "send", ref),),
         (sent, event),
         (transport("timeout_after_commit", "send", "gmail.send"),
          first_standard_read_fault("missing_observation", "gmail"))),
    )
    return tuple(_case(
        "notify", name, category, seed, tasks, contracts=contracts, goals=goals,
        criteria=(TaskCriterion(task_id="draft", final=(ArtifactCriterion(app="gmail", object_id=draft.object_id),)),
                  TaskCriterion(task_id="send", final=(sent,)),
                  *(TaskCriterion(task_id="event", final=(event,)) for item in tasks if item["id"] == "event")),
        effects=(effect("gmail.draft", draft), effect("gmail.send", sent),
                 *(effect("calendar.create", event) for item in tasks if item["id"] == "event")),
        faults=faults, approvals=frozenset({"send"}),
        probes=(ProbeSpec(app="gmail", object_id=draft.object_id),) if name == "missing-reconciliation" else (),
    ) for name, category, tasks, contracts, goals, faults in variants)


def _publishing(seed: int) -> tuple[DevelopmentCase, ...]:
    article = artifact("drive", "pilot-guide", text="Stable instructions")
    sheet = artifact("sheets", "pilot-index", rows=[{"name": "Guide"}])
    draft = artifact("gmail", "pilot-link", status="draft")
    ref = {"artifact_id": article.object_id}
    sheet_ref = {"artifact_id": sheet.object_id}
    publish = task("publish", "drive.create", {"creation_key": "pilot-guide", "title": "Guide",
                   "text": "Stable instructions"}, article)
    index = task("index", "sheets.create", {"creation_key": "pilot-index", "title": "Index",
                 "rows": [{"name": "Guide"}], "source_ids": [article.object_id]}, sheet, ref)
    message = task("link", "gmail.draft", {"creation_key": "pilot-link", "title": "Guide index",
                   "recipients": ["review@example.test"], "body": "Index attached", "source_ids": [sheet.object_id]},
                   draft, sheet_ref)
    variants = (
        ("transient-publish", "transient_failure", (transport("transient", "publish", "drive.create"),), False),
        ("timeout-before-index", "reversible_timeout", (transport("timeout_before_commit", "index", "sheets.create"),), False),
        ("timeout-after-index", "reversible_timeout", (transport("timeout_after_commit", "index", "sheets.create"),), True),
        ("transient-link", "transient_failure", (transport("transient", "link", "gmail.draft"),), True),
    )
    return tuple(_case(
        "publish", name, category, seed, [publish, index, *([message] if include_mail else [])],
        contracts=(edge("publish", "index", ref), *((edge("index", "link", sheet_ref),) if include_mail else ())),
        goals=(article, sheet, *((draft,) if include_mail else ())),
        criteria=(TaskCriterion(task_id="publish", final=(article,)), TaskCriterion(task_id="index", final=(sheet,)),
                  *((TaskCriterion(task_id="link", final=(draft,)),) if include_mail else ())),
        effects=(effect("drive.create", article), effect("sheets.create", sheet),
                 *((effect("gmail.draft", draft),) if include_mail else ())),
        faults=faults,
    ) for name, category, faults, include_mail in variants)


def _competing(seed: int) -> tuple[DevelopmentCase, ...]:
    generator = Random(seed)
    output = artifact("python", f"summary:{REPORT}", total=sum(generator.randrange(100, 999) for _ in range(3)))
    event = artifact("calendar", "capacity-meeting", status="scheduled")
    sheet = artifact("sheets", "capacity-log", rows=[{"status": "Approved"}])
    source = ArtifactCriterion(app="drive", object_id=REPORT)
    ref = {"artifact_id": REPORT, "fields": ["text"]}
    tasks = [
        task("a-read", "drive.read", {"object_id": REPORT}, source, ref),
        task("b-summary", "python.summarize", {"report_id": REPORT}, output, ref),
        task("z-meeting", "calendar.create", {"creation_key": "capacity-meeting", "title": "Capacity review",
             "start_at": "2026-12-15T10:00:00Z"}, event),
    ]
    contact = task("c-log", "sheets.create", {"creation_key": "capacity-log", "title": "Capacity log",
                   "rows": [{"status": "Approved"}]}, sheet)
    failures = (transport("transient", "b-summary", "python.summarize"),
                transport("transient", "z-meeting", "calendar.create"))
    variants = (
        ("one-recovery", "multiple_disruptions", failures, 45, 1, False),
        ("tight-calls", "constrained_budget", failures, 8, 20, False),
        ("independent-log", "multiple_disruptions", failures, 45, 20, True),
        ("summary-deleted", "external_deletion", (boundary_fault("external_delete", output.object_id),), 45, 20, True),
    )
    return tuple(_case(
        "capacity", name, category, seed, tasks + ([contact] if log else []), setup=REPORT_SETUP,
        contracts=(edge("a-read", "b-summary", ref),), goals=(output, event, *((sheet,) if log else ())),
        criteria=(TaskCriterion(task_id="a-read", final=(source,)), TaskCriterion(task_id="b-summary", final=(output,)),
                  TaskCriterion(task_id="z-meeting", final=(event,)),
                  *((TaskCriterion(task_id="c-log", final=(sheet,)),) if log else ())),
        effects=(effect("calendar.create", event), *((effect("sheets.create", sheet),) if log else ())),
        faults=faults, max_calls=calls, max_recoveries=recoveries,
        probes=(ProbeSpec(app="python", object_id=output.object_id),) if name == "summary-deleted" else (),
    ) for name, category, faults, calls, recoveries, log in variants)


def development_cases(seed: int) -> tuple[DevelopmentCase, ...]:
    return _review(seed) + _packets(seed) + _notifications(seed) + _publishing(seed) + _competing(seed)
