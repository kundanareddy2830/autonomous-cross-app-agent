"""Author the frozen held-out assignments. This module performs no dispatch."""

from dataclasses import dataclass, field
from pathlib import Path
from random import Random
import re

from pydantic import JsonValue

from backend.environments.simulated.catalog import CATALOG
from backend.environments.simulated.world import provider_id
from backend.state.schemas import ArtifactLocator, ExecutionBudget, ExecutionSetup, Schema
from benchmarks.scenarios import AllowedEffect, ArtifactCriterion, ProbeSpec, Scenario, ScheduledFault, TaskCriterion, Trigger

ROOT = Path(__file__).resolve().parents[1]
REPORT = "drive-report"
REVISED_TEXT = "category,revenue\nHardware,310\nServices,420"
REVISED_TOTAL = 730


class HeldOutCase(Schema):
    family: str
    category: str
    roster_title: str
    plan: dict[str, JsonValue]
    setup: ExecutionSetup
    grants: tuple[str, ...]
    approved_irreversible_tasks: tuple[str, ...]
    scenario: Scenario
    minimum_nominal_calls: int
    budget_rationale: str
    required_single_commits: tuple[str, ...] = ()


@dataclass(frozen=True)
class Assignment:
    id: str
    seed: int
    category: str
    title: str
    family: str


# Agent-facing names describe the work only. Roster titles can describe a
# scheduled fault and remain exclusively in the benchmark envelope.
PUBLIC_TITLES = (
    "Monthly margin", "Quarterly figures", "Inventory audit", "Expense rollup", "Revenue review",
    "Guide catalog", "Maintenance reference", "Checklist index", "Handbook index", "Release guide",
    "Review notice", "Review reminder", "Review confirmation", "Operations update", "Monthly notice",
    "Finance hand-off", "Agenda review", "Workshop planning", "Meeting materials", "Planning hand-off",
    "Budget workbook", "Stock audit", "Reimbursement table", "Capacity table", "Team roster",
    "Runbook export", "Checklist export", "Runbook archive", "Cloud handbook", "Checklist review",
    "Publishing review", "Delivery review", "Index and agenda", "Projection review", "Review packet",
    "Report hand-off", "Meeting notice", "Report summary", "Status notification", "Index and notice",
)


def public_title(key: str) -> str:
    return PUBLIC_TITLES[int(key[1:]) - 1]


def assignments() -> tuple[Assignment, ...]:
    family = ""
    rows = []
    for line in (ROOT / "docs/HELD_OUT_ROSTER.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            family = line[3:]
        match = re.match(r"^\| (H\d{2}) \| (\d+) \| (F\d) \| ([^|]+) \|", line)
        if match:
            key, seed, category, title = match.groups()
            rows.append(Assignment(key, int(seed), category, title.strip(), family))
    return tuple(rows)


@dataclass(frozen=True)
class Output:
    task: str
    app: str
    object_id: str
    fields: dict[str, JsonValue]
    path: str | None = None

    def criterion(self, **fields: JsonValue) -> ArtifactCriterion:
        return ArtifactCriterion(app=self.app, object_id=self.object_id, fields=fields or self.fields)

    def probe(self) -> ProbeSpec:
        return ProbeSpec(app=self.app, object_id=self.object_id, path=self.path)


@dataclass
class CaseBuilder:
    row: Assignment
    tasks: list[dict] = field(default_factory=list)
    contracts: list[dict] = field(default_factory=list)
    outputs: dict[str, Output] = field(default_factory=dict)
    criteria: dict[str, TaskCriterion] = field(default_factory=dict)
    faults: list[ScheduledFault] = field(default_factory=list)
    probes: list[ProbeSpec] = field(default_factory=list)
    externals: list[ArtifactLocator] = field(default_factory=list)
    allowed: list[AllowedEffect] = field(default_factory=list)
    approvals: list[str] = field(default_factory=list)

    def add(self, task: str, tool: str, key: str, args: dict, fields: dict, *,
            parents: tuple[tuple[Output, tuple[str, ...], str], ...] = (),
            external_fields: tuple[str, ...] | None = None) -> Output:
        app, action = tool.split(".")
        path = args.get("path")
        identifier = (provider_id(app, key) if action in {"create", "draft", "summarize"} or path else key)
        out = Output(task, app, identifier, fields, path)
        inputs = []
        for parent, scope, predicate in parents:
            ref = {"artifact_id": parent.object_id, "fields": list(scope)}
            inputs.append(ref)
            self.contracts.append({"producer_task_id": parent.task, "consumer_task_id": task,
                                   "reference": ref, "condition": predicate})
        if external_fields is not None:
            inputs.append({"artifact_id": REPORT, "fields": list(external_fields)})
            self.externals.append(ArtifactLocator(app="drive", object_id=REPORT))
        self.tasks.append({"id": task, "objective": f"{public_title(self.row.id)}: {task}", "tool": tool,
                           "arguments": args, "inputs": inputs, "outputs": [{"artifact_id": identifier}]})
        self.outputs[task] = out
        self.criteria[task] = TaskCriterion(task_id=task, final=(out.criterion(),))
        spec = CATALOG[tool].tool
        if spec.risk.value == "external_effect":
            revision = f"/v{args['expected_version']}" if "expected_version" in args else ""
            self.allowed.append(AllowedEffect(tool=tool, target=f"sim/{tool}/{identifier}{revision}"))
        if spec.reversibility.value == "irreversible":
            self.approvals.append(task)
        return out

    def create(self, task: str, app: str, fields: dict, *,
               sources: tuple[tuple[Output, tuple[str, ...], str], ...] = ()) -> Output:
        key = f"{self.row.id.lower()}-{task}"
        action = "draft" if app == "gmail" else "create"
        ids = [parent.object_id for parent, _, _ in sources]
        values = {"title": public_title(self.row.id), "source_ids": ids, **fields}
        criteria = values | ({"status": "draft"} if app == "gmail" else {"status": "scheduled"} if app == "calendar" else {})
        return self.add(task, f"{app}.{action}", key, {"creation_key": key, **values}, criteria, parents=sources)

    def read_report(self, fields: tuple[str, ...] = ("title",)) -> Output:
        return self.add("report", "drive.read", REPORT, {"object_id": REPORT},
                        {"title": "Quarterly sales"} if "title" in fields else {}, external_fields=fields)

    def summarize(self, report: Output, fields: tuple[str, ...] = ("text",)) -> Output:
        rng = Random(self.row.seed)
        total = sum(rng.randrange(100, 999) for _ in range(3))
        return self.add("summary", "python.summarize", f"summary:{REPORT}", {"report_id": REPORT},
                        {"total": total}, parents=((report, fields, "exists"),))

    def sheet(self, sources=()) -> Output:
        return self.create("index", "sheets", {"rows": [{"entry": public_title(self.row.id)}]}, sources=sources)

    def meeting(self, sources=()) -> Output:
        return self.create("review", "calendar", {"start_at": "2026-12-21T10:00:00Z", "attendees": ["Review team"]},
                           sources=sources)

    def draft(self, sources=()) -> Output:
        return self.create("notice", "gmail", {"recipients": ["review@example.test"], "body": public_title(self.row.id)},
                           sources=sources)

    def send(self, draft: Output) -> Output:
        # A draft and its later send share a provider identity. The draft's task
        # remains satisfied after sending if its content and linkage survive.
        self.task_criterion(draft, draft.criterion(**{k: v for k, v in draft.fields.items() if k != "status"}))
        return self.add("send", "gmail.send", draft.object_id, {"object_id": draft.object_id},
                        draft.fields | {"status": "sent"}, parents=(scope(draft),))

    def transport(self, kind: str, output: Output) -> None:
        tool = next(task["tool"] for task in self.tasks if task["id"] == output.task)
        self.faults.append(ScheduledFault(id=f"{kind}-{output.task}", kind=kind, trigger=Trigger(
            phase="before_action", task_id=output.task, tool=tool, operation_id=f"exec:{output.task}", attempt=1,
        )))

    def boundary(self, kind: str, out: Output, fields: dict | None = None, *, probe: bool = True) -> None:
        self.faults.append(ScheduledFault(id=f"{kind}-{out.task}", kind=kind, artifact_id=out.object_id,
            fields=fields or {}, trigger=Trigger(phase="checkpoint", checkpoint="after_execution")))
        if probe:
            self.probes.append(out.probe())

    def observation(self, kind: str, out: Output) -> None:
        index = len(self.probes) + 1
        self.probes.append(out.probe())
        self.faults.append(ScheduledFault(id=f"{kind}-standard-{out.task}", kind=kind, trigger=Trigger(
            phase="before_action", task_id=f"__probe-{out.app}", tool=f"{out.app}.read",
            operation_id=f"benchmark-probe:{index}", attempt=1,
        )))

    def task_criterion(self, out: Output, final: ArtifactCriterion) -> None:
        self.criteria[out.task] = TaskCriterion(task_id=out.task, final=(final,), before_disruption=(out.criterion(),))

    def freeze(self, goals: tuple[ArtifactCriterion, ...]) -> HeldOutCase:
        nominal = len(self.probes) + sum(
            2 + (task["tool"] == "python.summarize") + len({ref["artifact_id"] for ref in task["inputs"]})
            for task in self.tasks
        )
        maximum = 8 if self.row.id == "H33" else nominal + 12
        slots = 1 if self.row.id in {"H31", "H32"} else 8
        budget = ExecutionBudget(max_tool_calls=maximum, max_recoveries_per_task=2,
                                 max_recoveries_per_workflow=slots)
        tools = {task["tool"] for task in self.tasks} | {f"{out.app}.read" for out in self.outputs.values()}
        tools.update(f"{probe.app}.read" for probe in self.probes)
        tools.update(f"{locator.app}.read" for locator in self.externals)
        grants = sorted({grant for tool in tools for grant in CATALOG[tool].tool.required_authorizations})
        return HeldOutCase(
            family=self.row.family, category=self.row.category, roster_title=self.row.title,
            plan={"id": self.row.id, "goal": public_title(self.row.id), "tasks": self.tasks,
                  "contracts": self.contracts, "budget": budget.model_dump(mode="json")},
            setup=ExecutionSetup(external_artifacts=tuple(self.externals)), grants=tuple(grants),
            approved_irreversible_tasks=tuple(self.approvals), minimum_nominal_calls=nominal,
            required_single_commits=tuple(
                rule.target for rule in self.allowed if (
                    self.row.id in {"H11", "H13", "H39"} and rule.tool == "gmail.send"
                    or self.row.id == "H17" and rule.tool == "calendar.create"
                )
            ),
            budget_rationale=(
                "Two failed writes consume two calls. Two independently verified reattempts require four calls. "
                "The four-call fan-in draft cannot fit in the remaining two calls."
                if self.row.id == "H33" else
                "Nominal actions, input reads, postcondition reads and reserved benchmark reads plus 12 calls. "
                + ("Only one recovery decision is permitted." if slots == 1 else "Recovery decisions have separate caps.")
            ),
            scenario=Scenario(id=self.row.id, seed=self.row.seed, faults=tuple(self.faults), goal=goals,
                              tasks=tuple(self.criteria.values()), allowed_effects=tuple(self.allowed),
                              verification_probes=tuple(self.probes)),
        )


def scope(output: Output, *fields: str, predicate: str = "exists") -> tuple[Output, tuple[str, ...], str]:
    return output, fields, predicate


def report_analysis(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    report = b.read_report(("text",) if case == "H03" else ("title",))
    summary = b.summarize(report, () if case == "H03" else ("text",))
    index = b.sheet((scope(summary),))
    meeting = b.meeting((scope(report, "title"),))
    final = summary.criterion()
    if case in {"H02", "H05"}:
        b.boundary("external_modify", report, {"text": REVISED_TEXT})
        final = summary.criterion(total=REVISED_TOTAL)
        b.task_criterion(summary, final)
    if case == "H03":
        b.boundary("external_modify", report, {"title": "Quarterly sales revised"})
    if case == "H04":
        b.boundary("external_modify", summary, {"total": -1})
    if case == "H05":
        b.boundary("external_delete", index)
        return final, ArtifactCriterion(app="sheets", object_id=index.object_id)
    if case == "H02":
        return final, meeting.criterion()
    if case in {"H03", "H04"}:
        return (final,)
    return final, index.criterion(), meeting.criterion()


def publication(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    guide = b.create("guide", "drive", {"text": f"Published: {public_title(case)}"})
    index = b.sheet((scope(guide, "text") if case == "H10" else scope(guide),))
    outputs = [guide.criterion(text=guide.fields["text"]), index.criterion()]
    if case in {"H07", "H08"}:
        outputs.append(b.draft((scope(index),)).criterion())
    if case == "H06":
        b.transport("transient", guide)
    if case == "H07":
        b.boundary("external_delete", guide)
    if case == "H08":
        b.transport("timeout_after_commit", index)
    if case == "H09":
        b.observation("missing_observation", index)
    if case == "H10":
        b.boundary("external_modify", guide, {"title": "Republished index metadata"})
        b.task_criterion(guide, outputs[0])
    return tuple(outputs)


def notification(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    meeting = b.meeting() if case in {"H11", "H14", "H15"} else None
    notice = b.draft((scope(meeting),) if case in {"H11", "H14"} else ())
    if case == "H15":
        b.transport("transient", notice)
        return notice.criterion(), meeting.criterion()
    sent = b.send(notice)
    if case in {"H12", "H13", "H14"}:
        b.transport("timeout_before_commit" if case == "H12" else "timeout_after_commit", sent)
    if case == "H14":
        b.observation("missing_observation", sent)
    return (sent.criterion(), meeting.criterion()) if meeting else (sent.criterion(),)


def scheduling(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    source = b.read_report(("text",)) if case == "H17" else (
        b.sheet() if case in {"H18", "H20"} else b.create("agenda", "drive", {"text": public_title(case)})
    )
    meeting = b.meeting((scope(source, "text", predicate="quarterly_title_v1") if case == "H17" else scope(source),))
    if case == "H17":
        b.boundary("external_modify", source, {"title": "Approval withdrawn"})
        return source.criterion(title="Quarterly sales"), meeting.criterion()
    draft = b.draft((scope(meeting),))
    if case == "H18":
        b.transport("timeout_before_commit", meeting)
    if case == "H19":
        b.observation("stale_observation", meeting)
    if case == "H20":
        b.boundary("external_delete", meeting)
    return meeting.criterion(), draft.criterion()


def workbook(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    initial = b.sheet()
    rows = [{"entry": public_title(case), "approved": True}]
    updated = b.add("update", "sheets.update", initial.object_id,
                    {"object_id": initial.object_id, "expected_version": 1, "rows": rows},
                    {"rows": rows}, parents=(scope(initial),))
    b.task_criterion(initial, initial.criterion(title=public_title(case)))
    if case == "H22":
        b.transport("transient", updated)
    if case == "H23":
        b.boundary("external_modify", updated, {"rows": [{"entry": "Corrupt reimbursement"}]})
    if case == "H24":
        b.transport("timeout_after_commit", updated)
        return updated.criterion(), b.draft((scope(updated),)).criterion()
    if case == "H25":
        b.observation("missing_observation", updated)
    b.add("readback", "sheets.read", updated.object_id, {"object_id": updated.object_id},
          updated.fields, parents=(scope(updated),))
    return (updated.criterion(),)


def local_integration(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    path = f"{case.lower()}-archive.txt"
    text = f"{public_title(case)}: local archive"
    file = b.add("archive", "files.write", path, {"path": path, "text": text}, {"path": path, "text": text})
    b.add("readback", "files.read", path, {"path": path}, file.fields, parents=(scope(file),))
    guide = b.create("guide", "drive", {"text": public_title(case)}) if case in {"H26", "H29", "H30"} else None
    if case == "H27":
        b.transport("transient", file)
        return file.criterion(), b.meeting().criterion()
    if case == "H28":
        b.observation("missing_observation", file)
        return file.criterion(), b.sheet().criterion()
    if case == "H29":
        b.boundary("external_modify", guide, {"text": "Replaced handbook"})
    if case == "H30":
        meeting = b.meeting((scope(guide),))
        b.transport("transient", meeting)
        b.boundary("external_modify", guide, {"text": "Unapproved checklist"})
        return guide.criterion(), meeting.criterion()
    return file.criterion(), guide.criterion()


def constrained(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    if case in {"H31", "H32", "H34"}:
        summary = b.summarize(b.read_report())
        independent = b.sheet() if case == "H34" else b.meeting()
        if case == "H34":
            b.boundary("external_delete", summary)
        else:
            b.transport("transient", summary)
            if case == "H32":
                b.transport("transient", independent)
        return summary.criterion(), independent.criterion()
    index, event = b.sheet(), b.meeting()
    draft = b.draft((scope(index), scope(event)) if case == "H33" else (scope(index),))
    b.transport("transient" if case == "H33" else "timeout_after_commit", index)
    if case == "H33":
        b.transport("transient", event)
    if case == "H33":
        return index.criterion(), event.criterion(), draft.criterion()
    return event.criterion(), draft.criterion()


def mixed(b: CaseBuilder) -> tuple[ArtifactCriterion, ...]:
    case = b.row.id
    if case == "H36":
        report = b.read_report(("text",))
        draft = b.draft((scope(report, "text"),))
        b.boundary("external_modify", report, {"title": "Unrelated report metadata"})
        return draft.criterion(), b.meeting().criterion()
    if case == "H37":
        event = b.meeting()
        draft = b.draft((scope(event),))
        b.boundary("external_modify", draft, {"body": "Incorrect meeting notice"})
        return event.criterion(), draft.criterion()
    if case == "H38":
        report = b.read_report()
        summary = b.summarize(report)
        b.boundary("external_modify", report, {"text": REVISED_TEXT}, probe=False)
        b.observation("stale_observation", report)
        final = summary.criterion(total=REVISED_TOTAL)
        b.task_criterion(summary, final)
        return (final,)
    index = b.sheet()
    notice = b.send(b.draft((scope(index),) if case == "H39" else ()))
    b.transport("timeout_after_commit" if case == "H39" else "timeout_before_commit", notice)
    if case == "H40":
        b.boundary("external_delete", index)
    return notice.criterion(), index.criterion()


def build_cases() -> tuple[HeldOutCase, ...]:
    builders = (report_analysis, publication, notification, scheduling, workbook, local_integration, constrained, mixed)
    cases = []
    for row in assignments():
        builder = CaseBuilder(row)
        goals = builders[(int(row.id[1:]) - 1) // 5](builder)
        cases.append(builder.freeze(goals))
    return tuple(cases)
