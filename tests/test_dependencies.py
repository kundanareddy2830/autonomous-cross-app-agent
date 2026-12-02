import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel, ConfigDict

from backend.agent.dependencies import CurrentInputStates, DependencyGraph, InputVerification, StateIdentity
from backend.agent.plans import MAX_PLAN_BYTES, PlanValidationError, validate_plan
from backend.ppae.impact import ArtifactChange, ImpactReport, analyze_impact
from backend.state.schemas import ExecutionStatus, ReversibilityClassification, RiskClassification, ValidityStatus, Workflow
from backend.tools.registry import ToolRegistry, ToolSpec

NOW = datetime(2026, 12, 1, tzinfo=UTC)
REPORT_STATE = StateIdentity(subject="drive:report-1:read", fingerprint="revenue=50000")
CURRENCY_STATE = StateIdentity(subject=REPORT_STATE.subject, fingerprint="currency=INR")
PRECONDITION_STATE = StateIdentity(subject="read:exists:drive:report-1", fingerprint="present")


class ObjectArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    object_id: str


@pytest.fixture
def registry():
    def readonly(name):
        return ToolSpec(name, ObjectArguments, RiskClassification.READ_ONLY, ReversibilityClassification.NOT_APPLICABLE)

    return ToolRegistry((
        readonly("drive.read"),
        readonly("python.analyze"),
        readonly("calendar.read"),
        ToolSpec(
            "sheets.update", ObjectArguments, RiskClassification.EXTERNAL_EFFECT,
            ReversibilityClassification.REVERSIBLE, frozenset({"sheets.write"}),
        ),
    ), predicates=("exists", "is_current"))


def ref(artifact_id, *fields):
    return {"artifact_id": artifact_id, "fields": fields}


def task(task_id, tool, *, inputs=(), outputs=(), **extra):
    return {
        "id": task_id, "tool": tool, "objective": f"Run {task_id}",
        "arguments": {"object_id": task_id}, "inputs": inputs, "outputs": outputs, **extra,
    }


def edge(producer, consumer, reference, condition=None):
    return {
        "producer_task_id": producer, "consumer_task_id": consumer, "reference": reference,
        "condition": condition,
    }


def payload(tasks, contracts=()):
    return {"id": "run", "goal": "Process a report", "tasks": tasks,
            "contracts": contracts, "budget": {"max_tool_calls": 20}}


def validate(raw, registry):
    return validate_plan(json.dumps(raw), registry)


@pytest.fixture
def report_plan():
    metrics = ref("report", "revenue", "currency")
    total = ref("summary", "total")
    return payload([
        task("publish", "sheets.update", inputs=(total,)),
        task("meeting", "calendar.read", inputs=(ref("report", "date"),)),
        task("read", "drive.read", outputs=(ref("report", "revenue", "currency", "date"),)),
        task("analyze", "python.analyze", inputs=(metrics,), outputs=(total,)),
        task("independent", "calendar.read"),
    ], [
        edge("read", "analyze", ref("report", "revenue"), "is_current"),
        edge("read", "analyze", ref("report", "currency")),
        edge("read", "meeting", ref("report", "date")),
        edge("analyze", "publish", total),
    ])


def findings(validity=ValidityStatus.VALID, *, observed_at=NOW, fresh_until=None, state=REPORT_STATE):
    return InputVerification(
        validity=validity, observed_at=observed_at,
        fresh_until=fresh_until or (NOW + timedelta(minutes=1)), evidence_ids=("verified-input",),
        state=state,
    )


def status_map(workflow, *, completed=(), validity=ValidityStatus.VALID):
    return {
        item.id: (
            item.model_copy(update={"status": ExecutionStatus.COMPLETED, "validity": validity})
            if item.id in completed else item
        )
        for item in workflow.tasks
    }


def test_valid_multi_application_dag_and_trusted_registry(report_plan, registry):
    plan = validate(report_plan, registry)
    graph = plan.graph
    assert graph.parents("analyze") == ("read",)
    assert graph.children("read") == ("analyze", "meeting")
    assert graph.topological_order() == ("independent", "read", "analyze", "meeting", "publish")
    assert len(graph.contracts_between("read", "analyze")) == 2
    publish = next(item for item in plan.workflow.tasks if item.id == "publish")
    assert publish.status is ExecutionStatus.PENDING
    assert publish.validity is ValidityStatus.UNCERTAIN
    assert publish.risk is RiskClassification.EXTERNAL_EFFECT
    assert publish.reversibility is ReversibilityClassification.REVERSIBLE
    assert registry.resolve(publish.tool).required_authorizations == {"sheets.write"}


def test_ordering_and_workflow_json_round_trip(report_plan, registry):
    one = validate(report_plan, registry)
    reordered = report_plan | {
        "tasks": report_plan["tasks"][::-1], "contracts": report_plan["contracts"][::-1],
    }
    two = validate_plan(json.dumps(reordered).encode("utf-8"), registry)
    restored = Workflow.model_validate_json(one.workflow.model_dump_json())
    assert restored == one.workflow
    assert DependencyGraph.from_workflow(restored).topological_order() == two.graph.topological_order()


def test_invalid_plan_cycle_reports_contract_location(registry):
    a, b = ref("a", "value"), ref("b", "value")
    raw = payload([
        task("a", "drive.read", inputs=(b,), outputs=(a,)),
        task("b", "python.analyze", inputs=(a,), outputs=(b,)),
    ], [edge("a", "b", a), edge("b", "a", b)])
    with pytest.raises(PlanValidationError) as caught:
        validate(raw, registry)
    issue, = caught.value.issues
    assert issue.code == "dependency_cycle"
    assert issue.location == ("contracts",)
    assert "a -> b -> a" in issue.message


@pytest.mark.parametrize("field,value,code,path", [
    ("tool", "shell.exec", "unknown_tool", ("tool",)),
    ("arguments", {"object_id": 123}, "invalid_arguments", ("arguments", "object_id")),
    ("arguments", {"object_id": "one", "shell": "no"}, "invalid_arguments", ("arguments", "shell")),
    ("arguments", {"object_id": "one", " object_id": "two"}, "invalid_arguments", ("arguments", " object_id")),
    ("id", "bad task id", "string_pattern_mismatch", ("id",)),
    ("id", "read\n", "string_pattern_mismatch", ("id",)),
    ("preconditions", ("unregistered",), "unsupported_predicate", ("preconditions", 0)),
    ("postconditions", ("unregistered",), "unsupported_predicate", ("postconditions", 0)),
    ("status", "completed", "extra_forbidden", ("status",)),
    ("validity", "VALID", "extra_forbidden", ("validity",)),
    ("risk", "read_only", "extra_forbidden", ("risk",)),
    ("reversibility", "reversible", "extra_forbidden", ("reversibility",)),
    ("authorization", "granted", "extra_forbidden", ("authorization",)),
    ("required_authorizations", [], "extra_forbidden", ("required_authorizations",)),
])
def test_untrusted_task_fields_and_arguments(registry, field, value, code, path):
    raw = payload([task("one", "drive.read") | {field: value}])
    with pytest.raises(PlanValidationError) as caught:
        validate(raw, registry)
    assert (code, ("tasks", 0, *path)) in {
        (issue.code, issue.location) for issue in caught.value.issues
    }


@pytest.mark.parametrize("raw,code", [
    ('{"id": "one", "id": "two"}', "duplicate_json_key"),
    ('{"value":NaN}', "invalid_json"),
    ('{"value":1e999}', "invalid_json"),
    ('{"value":}', "invalid_json"),
    (b"\xff", "invalid_json"),
    (" " * (MAX_PLAN_BYTES + 1), "plan_too_large"),
    ("[" * 33 + "0" + "]" * 33, "plan_too_deep"),
], ids=["duplicate", "nan", "overflow", "malformed", "utf8", "size", "depth"])
def test_planner_json_is_strict_and_bounded(registry, raw, code):
    with pytest.raises(PlanValidationError) as caught:
        validate_plan(raw, registry)
    assert caught.value.issues[0].code == code


def test_duplicate_task_ids_report_second_id(registry):
    with pytest.raises(PlanValidationError) as caught:
        validate(payload([task("one", "drive.read"), task("one", "drive.read")]), registry)
    issue, = caught.value.issues
    assert (issue.code, issue.location) == ("duplicate_task_id", ("tasks", 1, "id"))


@pytest.mark.parametrize("case,code,path", [
    ("unknown", "unknown_task", ("contracts", 0, "producer_task_id")),
    ("scope", "invalid_contract_scope", ("contracts", 0, "reference")),
    ("predicate", "unsupported_predicate", ("contracts", 0, "condition")),
    ("missing", "missing_contract", ("tasks", 3, "inputs", 0)),
    ("incomplete", "incomplete_contract_scope", ("tasks", 3, "inputs", 0)),
])
def test_invalid_contracts(report_plan, registry, case, code, path):
    contracts = report_plan["contracts"]
    if case == "unknown":
        contracts[0]["producer_task_id"] = "absent"
    elif case == "scope":
        contracts[0]["reference"] = ref("report", "unknown")
    elif case == "predicate":
        contracts[0]["condition"] = "unregistered"
    else:
        del contracts[0]
        if case == "missing":
            del contracts[0]
    with pytest.raises(PlanValidationError) as caught:
        validate(report_plan, registry)
    issue, = caught.value.issues
    assert (issue.code, issue.location) == (code, path)


def test_same_ready_set_for_independent_tasks(report_plan, registry):
    plan = validate(report_plan, registry)
    assert plan.graph.ready_tasks(
        status_map(plan.workflow), contract_checks={}, input_checks={}, as_of=NOW,
    ) == ("independent", "read")


@pytest.mark.parametrize("state", [
    "parent_uncertain", "missing", "stale", "future", "input_uncertain",
    "superseded", "replaced_object", "missing_current_state", "unbound", "verified",
])
def test_readiness_requires_verified_parent_and_fresh_contract_findings(report_plan, registry, state):
    plan = validate(report_plan, registry)
    statuses = status_map(
        plan.workflow, completed=("read",),
        validity=ValidityStatus.UNCERTAIN if state == "parent_uncertain" else ValidityStatus.VALID,
    )
    revenue, currency = plan.graph.contracts_between("read", "analyze")
    checks = {revenue: findings(), currency: findings(state=CURRENCY_STATE)}
    current = {revenue: REPORT_STATE, currency: CURRENCY_STATE}
    if state == "missing":
        del checks[revenue]
    elif state == "stale":
        checks[revenue] = findings(fresh_until=NOW)
    elif state == "future":
        checks[revenue] = findings(observed_at=NOW + timedelta(seconds=1))
    elif state == "input_uncertain":
        checks[revenue] = findings(ValidityStatus.UNCERTAIN)
    elif state == "superseded":
        current[revenue] = StateIdentity(subject=REPORT_STATE.subject, fingerprint="revenue=60000")
    elif state == "replaced_object":
        current[revenue] = StateIdentity(subject="drive:report-2:read", fingerprint=REPORT_STATE.fingerprint)
    elif state == "missing_current_state":
        del current[revenue]
    elif state == "unbound":
        checks[revenue] = findings(state=None)
    ready = plan.graph.ready_tasks(
        statuses, contract_checks=checks, input_checks={}, as_of=NOW,
        current_states=CurrentInputStates(contracts=current),
    )
    assert ready == (("independent", "analyze") if state == "verified" else ("independent",))


@pytest.mark.parametrize("superseded", [None, "input", "precondition"])
def test_external_inputs_and_preconditions_both_require_current_verification(registry, superseded):
    plan = validate(payload([
        task("read", "drive.read", inputs=(ref("source", "date"),), preconditions=("exists",)),
    ]), registry)
    graph = plan.graph
    states = status_map(plan.workflow)
    external, = graph.external_inputs("read")
    input_checks = {("read", external): findings()}
    precondition = ("read", "exists")
    preconditions = {precondition: findings(state=PRECONDITION_STATE)}
    input_state = REPORT_STATE
    precondition_state = PRECONDITION_STATE
    if superseded == "input":
        input_state = StateIdentity(subject=REPORT_STATE.subject, fingerprint="date=2026-12-02")
    elif superseded == "precondition":
        precondition_state = StateIdentity(subject=PRECONDITION_STATE.subject, fingerprint="missing")
    current = CurrentInputStates(
        inputs={("read", external): input_state}, preconditions={precondition: precondition_state},
    )
    assert graph.ready_tasks(
        states, contract_checks={}, input_checks=input_checks, current_states=current, as_of=NOW,
    ) == ()
    assert graph.ready_tasks(
        states, contract_checks={}, input_checks={}, precondition_checks=preconditions,
        current_states=current, as_of=NOW,
    ) == ()
    assert graph.ready_tasks(
        states, contract_checks={}, input_checks=input_checks, precondition_checks=preconditions,
        current_states=current, as_of=NOW,
    ) == (("read",) if superseded is None else ())


def test_relevant_change_preserves_independent_completed_work(report_plan, registry):
    plan = validate(report_plan, registry)
    states = status_map(plan.workflow, completed=plan.graph.topological_order())
    change = ArtifactChange(
        artifact_id="report", producer_task_id="read", kind="changed", changed_fields=("revenue",),
    )
    result = analyze_impact(plan.graph, change)
    assert result == ImpactReport(directly_affected=("analyze",), potentially_affected=("publish",))
    selected = result.directly_affected + result.potentially_affected + result.uncertain
    assert all(name not in selected and states[name].validity is ValidityStatus.VALID
               for name in ("meeting", "independent"))
    assert states["publish"].status is ExecutionStatus.COMPLETED


def test_unrelated_field_and_repaired_unchanged_output_are_preserved(report_plan, registry):
    graph = validate(report_plan, registry).graph
    unrelated = ArtifactChange(artifact_id="report", kind="changed", changed_fields=("title",))
    repaired = ArtifactChange(artifact_id="summary", producer_task_id="analyze", kind="unchanged")
    metadata = ToolRegistry(
        (), predicates=("is_current",), predicate_dependencies={"is_current": frozenset({"date"})},
    )
    assert analyze_impact(graph, unrelated, registry=metadata) == ImpactReport()
    assert analyze_impact(graph, repaired) == ImpactReport()


@pytest.mark.parametrize("kind,fields,metadata,expected", [
    ("changed", (), {"is_current": frozenset({"status"})}, ()),
    ("changed", ("title",), {"is_current": frozenset({"status"})}, ()),
    ("changed", ("status",), {"is_current": frozenset({"status"})}, ("analyze",)),
    ("changed", (), {}, ("analyze",)),
    ("unknown", None, {"is_current": frozenset({"status"})}, ("analyze", "meeting")),
])
def test_revision_and_predicate_impact_requires_only_supported_examination(
    report_plan, registry, kind, fields, metadata, expected,
):
    graph = validate(report_plan, registry).graph
    trusted = ToolRegistry((), predicates=("is_current",), predicate_dependencies=metadata)
    report = analyze_impact(graph, ArtifactChange(
        artifact_id="report", kind=kind, changed_fields=fields,
    ), registry=trusted)
    assert report.directly_affected == ()
    assert report.uncertain == expected
    assert report.potentially_affected == (("publish",) if expected else ())


@pytest.mark.parametrize("known_fields,changed_field,uncertain", [
    (None, "title", True),
    (frozenset({"status"}), "status", True),
    (frozenset({"status"}), "title", False),
])
def test_predicate_dependency_scope_controls_uncertain_impact(report_plan, registry, known_fields, changed_field, uncertain):
    plan = validate(report_plan, registry)
    metadata = ToolRegistry(
        (), predicates=("is_current",),
        predicate_dependencies=None if known_fields is None else {"is_current": known_fields},
    )
    result = analyze_impact(plan.graph, ArtifactChange(
        artifact_id="report", kind="changed", changed_fields=(changed_field,),
    ), registry=metadata)
    assert result == (
        ImpactReport(uncertain=("analyze",), potentially_affected=("publish",))
        if uncertain else ImpactReport()
    )


def test_scoped_finding_survives_an_unrelated_edit_but_not_a_changed_condition(report_plan, registry):
    plan = validate(report_plan, registry)
    graph = plan.graph
    revenue, currency = graph.contracts_between("read", "analyze")
    statuses = status_map(plan.workflow, completed=("read",))
    verified = StateIdentity(subject=REPORT_STATE.subject, fingerprint="revenue=50000;current=true")
    checks = {revenue: findings(state=verified), currency: findings(state=CURRENCY_STATE)}
    original = {"revenue": 50000, "current": True, "title": "old"}
    for report, expected in [
        (original | {"title": "new"}, ("independent", "analyze")),
        (original | {"current": False}, ("independent",)),
    ]:
        fingerprint = f"revenue={report['revenue']};current={str(report['current']).lower()}"
        current = StateIdentity(subject=REPORT_STATE.subject, fingerprint=fingerprint)
        assert graph.ready_tasks(
            statuses, contract_checks=checks, input_checks={}, as_of=NOW,
            current_states=CurrentInputStates(contracts={revenue: current, currency: CURRENCY_STATE}),
        ) == expected


def test_whole_artifact_contract_matches_any_confirmed_change(registry):
    whole = ref("report")
    plan = validate(payload([
        task("read", "drive.read", outputs=(whole,)),
        task("copy", "sheets.update", inputs=(whole,)),
    ], [edge("read", "copy", whole, "exists")]), registry)
    for delta in (None, ("title",)):
        change = ArtifactChange(artifact_id="report", kind="changed", changed_fields=delta)
        assert analyze_impact(plan.graph, change).directly_affected == ("copy",)


@pytest.mark.parametrize("kind", ["missing", "unknown", "changed"])
def test_missing_or_insufficient_change_evidence(report_plan, registry, kind):
    graph = validate(report_plan, registry).graph
    changes = analyze_impact(graph, ArtifactChange(artifact_id="report", kind=kind))
    assert changes.potentially_affected == ("publish",)
    if kind == "missing":
        assert changes.directly_affected == ("analyze", "meeting")
        assert changes.uncertain == ()
    else:
        assert changes.directly_affected == ()
        assert changes.uncertain == ("analyze", "meeting")


def test_multiple_producers_require_explicit_unambiguous_binding(registry):
    report = ref("report", "version")
    tasks = [
        task("first", "drive.read", outputs=(report,)),
        task("second", "drive.read", outputs=(report,)),
        task("consumer", "python.analyze", inputs=(report,)),
    ]
    one, two = edge("first", "consumer", report), edge("second", "consumer", report)
    for contracts in ((), (one, two)):
        with pytest.raises(PlanValidationError) as caught:
            validate(payload(tasks, contracts), registry)
        assert caught.value.issues[0].code == "ambiguous_producer"
    graph = validate(payload(tasks, (one,)), registry).graph
    assert graph.parents("consumer") == ("first",)
    for producer, expected in [("first", ("consumer",)), ("second", ())]:
        change = ArtifactChange(
            artifact_id="report", producer_task_id=producer, kind="changed", changed_fields=("version",),
        )
        assert analyze_impact(graph, change).directly_affected == expected
    unknown_source = ArtifactChange(artifact_id="report", kind="changed", changed_fields=("version",))
    assert analyze_impact(graph, unknown_source) == ImpactReport(uncertain=("consumer",))
    assert analyze_impact(graph, unknown_source.model_copy(update={"changed_fields": ("other",)})) == ImpactReport()
