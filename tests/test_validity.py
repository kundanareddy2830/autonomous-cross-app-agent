import json
from datetime import UTC, datetime, timedelta

import pytest

from backend.agent.execution import WorkflowExecutor
from backend.agent.plans import validate_plan
from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.runtime import FaultKind, SimulatorHarness
from backend.ppae.impact import ChangeKind
from backend.ppae.validity import ValidityAnalyzer
from backend.state.schemas import (
    ArgumentBinding, ArtifactLocator, ArtifactReference, ExecutionBudget, ExecutionSetup, ExecutionStatus,
    OperationIdentity, RecoveryStrategy, ValidityStatus,
)
from backend.state.store import StateStore
from backend.tools.registry import ToolRegistry
from backend.verification.checks import PredicateRule
from backend.verification.runtime import RuntimeVerifier, authorize_simulated_effect
from experiments.planning_demo import example_proposal, example_request

REPORT = "drive-report"


def now():
    return datetime.now(UTC)


class Case:
    def __init__(self, directory, *, whole=False, predicate=False, mirror=False, fault=None):
        self.harness = SimulatorHarness(directory)
        self.path = directory / "validity.sqlite"
        catalog = simulator_registry()
        predicates = ("exists", "title-is-sales") if predicate else ("exists",)
        dependencies = {"exists": frozenset(), "title-is-sales": frozenset({"title"})}
        self.registry = ToolRegistry(
            catalog.specifications(), predicates=predicates,
            predicate_dependencies={name: dependencies[name] for name in predicates},
        )
        self.verifier = RuntimeVerifier({
            "title-is-sales": PredicateRule(
                lambda observation: observation.observed_values["title"] == "Quarterly sales",
                frozenset({"title"}),
            ),
        })
        self.grants = frozenset(
            grant for tool in self.registry.specifications() for grant in tool.required_authorizations
        )
        self.reopen()
        proposal = example_proposal(example_request().model_copy(update={"budget": ExecutionBudget(max_tool_calls=35)}))
        by_id = {task["id"]: task for task in proposal["tasks"]}
        self.summary = by_id["workbook"]["arguments"]["source_ids"][0]
        by_id["read"]["inputs"] = [{"artifact_id": REPORT, "fields": ["title"]}]
        by_id["summarize"]["inputs"] = [{"artifact_id": REPORT, "fields": ["text"]}]
        if not whole:
            by_id["meeting"]["inputs"] = [{"artifact_id": REPORT, "fields": ["title"]}]
        for contract in proposal["contracts"]:
            if (contract["producer_task_id"], contract["consumer_task_id"]) == ("read", "summarize"):
                contract["reference"] = by_id["summarize"]["inputs"][0]
                if predicate:
                    contract["condition"] = "title-is-sales"
            if not whole and (contract["producer_task_id"], contract["consumer_task_id"]) == ("read", "meeting"):
                contract["reference"] = by_id["meeting"]["inputs"][0]
        if mirror:
            proposal["tasks"].append(by_id["summarize"] | {"id": "mirror"})
            proposal["contracts"].append({
                "producer_task_id": "read", "consumer_task_id": "mirror", "reference": by_id["summarize"]["inputs"][0],
            })
        plan = validate_plan(json.dumps(proposal), self.registry)
        self.workflow = self.executor.submit(plan, setup=ExecutionSetup(
            external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),),
            argument_bindings=(ArgumentBinding(
                task_id="workbook", argument="rows",
                reference=ArtifactReference(artifact_id=self.summary), field="rows",
            ),),
        ))
        if fault is not None:
            self.harness.inject_fault(self.operation("summarize", "exec:summarize"), fault)
        self.initial = self.executor.run(self.workflow)

    def reopen(self):
        self.store = StateStore(self.path, effect_verifier=authorize_simulated_effect)
        self.runtime = self.harness.runtime(self.store, grants=self.grants)
        self.executor = WorkflowExecutor(self.store, self.runtime, self.verifier)
        self.analyzer = ValidityAnalyzer(self.store, self.verifier, registry=self.registry)

    def operation(self, task_id, name):
        return OperationIdentity(workflow_id=self.workflow, task_id=task_id, logical_operation_id=name, attempt=1)

    def observe(self, name, *, app="drive", object_id=REPORT, fault=None):
        op = self.operation(f"__probe-{app}", name)
        if fault is not None:
            self.harness.inject_fault(op, fault)
        request = self.runtime.prepare_intent(op, f"{app}.read", {"object_id": object_id})
        return self.runtime.execute(request)

    def assess(self, *, as_of=None, persist=True):
        return self.analyzer.assess(self.workflow, as_of=as_of or now(), persist=persist)


def assessments(report):
    return {item.task_id: item.assessment for item in report.tasks}


def test_unrelated_edit_preserves_all_verified_completed_work(tmp_path):
    case = Case(tmp_path)
    assert case.initial.completed
    case.harness.modify_artifact(REPORT, {"source_ids": ["other-fixture"]})
    case.observe("new-report")
    report = case.assess()
    assert report.completed_count == len(report.retained_completed_task_ids) == 5
    assert all(item.assessment.permissible_actions == (RecoveryStrategy.CONTINUE,) for item in report.tasks)
    assert not report.impact.directly_affected
    assert any(item.change.changed_fields == ("source_ids",) for item in report.deltas)


def test_relevant_change_invalidates_summary_while_its_old_output_still_exists(tmp_path):
    case = Case(tmp_path)
    before = len(case.store.attempt_history(case.workflow))
    case.harness.modify_artifact(REPORT, {"text": "category,revenue\nTools,42"})
    case.observe("new-report")
    report = case.assess()
    by_id = assessments(report)
    assert by_id["summarize"].validity is ValidityStatus.INVALID
    assert any("field_mismatch" in item for item in by_id["summarize"].reasons)
    assert by_id["summarize"].evidence_ids
    assert "summarize" in report.impact.directly_affected
    assert set(report.retained_completed_task_ids) == {"read", "meeting"}
    assert {"workbook", "draft"} <= set(report.impact.potentially_affected)
    assert by_id["workbook"].validity is ValidityStatus.UNCERTAIN
    assert len(case.store.attempt_history(case.workflow)) == before + 1


def test_revision_only_change_invalidates_whole_contract_but_preserves_scoped_consumers(tmp_path):
    case = Case(tmp_path, whole=True)
    case.harness.modify_artifact(REPORT, {"source_ids": []})
    case.observe("new-revision")
    report = case.assess()
    by_id = assessments(report)
    assert by_id["meeting"].validity is ValidityStatus.INVALID
    assert any("revision_mismatch" in item for item in by_id["meeting"].reasons)
    assert by_id["summarize"].validity is ValidityStatus.VALID
    assert "meeting" in report.impact.directly_affected
    assert any(item.change.changed_fields == () for item in report.deltas)


def test_predicate_dependencies_require_check_when_related_field_changes(tmp_path):
    case = Case(tmp_path, predicate=True)
    case.harness.modify_artifact(REPORT, {"title": "Withdrawn"})
    case.observe("predicate-change")
    report = case.assess()
    summary = assessments(report)["summarize"]
    assert summary.validity is ValidityStatus.INVALID
    assert any("predicate_false" in item for item in summary.reasons)
    assert "summarize" in report.impact.uncertain


@pytest.mark.parametrize("fault", [FaultKind.STALE_OBSERVATION, FaultKind.MISSING_OBSERVATION])
def test_latest_unusable_observation_does_not_certify_unchanged_inputs(tmp_path, fault):
    case = Case(tmp_path)
    case.observe("unusable", fault=fault)
    report = case.assess()
    assert not report.retained_completed_task_ids
    assert assessments(report)["read"].validity is ValidityStatus.UNCERTAIN
    assert any(item.change.kind is ChangeKind.UNKNOWN for item in report.deltas)
    assert RecoveryStrategy.PROBE in assessments(report)["read"].permissible_actions


def test_authoritative_deletion_invalidates_required_artifact(tmp_path):
    case = Case(tmp_path)
    case.harness.delete_artifact(REPORT)
    case.observe("deleted")
    report = case.assess()
    read = assessments(report)["read"]
    assert read.validity is ValidityStatus.INVALID
    assert any("artifact_missing" in item for item in read.reasons)
    assert RecoveryStrategy.SELECTIVE_REEXECUTION in read.permissible_actions
    assert any(item.change.kind is ChangeKind.MISSING for item in report.deltas)


def test_ambiguous_attempt_and_never_dispatched_children_are_not_reusable(tmp_path):
    case = Case(tmp_path, fault=FaultKind.TIMEOUT_AFTER_COMMIT)
    report = case.assess()
    by_id = assessments(report)
    assert by_id["summarize"].validity is ValidityStatus.UNCERTAIN
    assert "ambiguous_dispatch" in by_id["summarize"].reasons
    assert "not_dispatched" in by_id["workbook"].reasons
    assert "upstream_revalidation_required" in by_id["workbook"].reasons
    assert set(by_id["summarize"].permissible_actions) == {RecoveryStrategy.PROBE, RecoveryStrategy.HUMAN_INTERVENTION}


def test_explicit_producer_deltas_and_failed_postconditions_are_separate(tmp_path):
    case = Case(tmp_path, mirror=True)
    assert case.initial.completed
    case.harness.modify_artifact(case.summary, {"total": -1})
    case.observe("changed-summary", app="python", object_id=case.summary)
    report = case.assess()
    by_id = assessments(report)
    assert by_id["mirror"].validity is ValidityStatus.INVALID
    assert "postconditions:field_mismatch" in by_id["summarize"].reasons
    assert {item.change.producer_task_id for item in report.deltas if item.change.artifact_id == case.summary} == {
        "summarize", "mirror",
    }
    assert by_id["meeting"].validity is ValidityStatus.VALID


def test_persisted_assessments_keep_execution_status_and_resume_cannot_reuse_invalid_inputs(tmp_path):
    case = Case(tmp_path)
    case.harness.modify_artifact(REPORT, {"text": "category,revenue\nNew,1"})
    case.observe("changed-report")
    moment = now()
    report = case.assess(as_of=moment)
    case.reopen()
    reopened = {task.id: task for task in case.store.load_workflow(case.workflow).tasks}
    assert reopened["summarize"].status is ExecutionStatus.COMPLETED
    assert reopened["summarize"].validity is ValidityStatus.INVALID
    assert reopened["summarize"].validity_assessment == assessments(report)["summarize"]
    assert case.assess(as_of=moment, persist=False) == report
    old_actions = [item for item in case.store.attempt_history(case.workflow)
                   if item.request.operation.logical_operation_id.startswith("exec:")]
    resumed = case.executor.run(case.workflow)
    assert not resumed.completed
    assert [item for item in case.store.attempt_history(case.workflow)
            if item.request.operation.logical_operation_id.startswith("exec:")] == old_actions
    assert any(event.task_id == "summarize" and "field_mismatch" in event.code for event in resumed.events)


def test_expired_observations_and_evaluator_isolation(tmp_path, monkeypatch):
    case = Case(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("PPAE attempted to access evaluator-only data")

    monkeypatch.setattr(SimulatorHarness, "evaluator_snapshot", forbidden)
    monkeypatch.setattr(SimulatorHarness, "evaluator_effects", forbidden)
    past = case.assess(persist=False)
    assert len(past.retained_completed_task_ids) == 5
    future = case.assess(as_of=now() + timedelta(minutes=6))
    assert not future.retained_completed_task_ids
    assert future.impact.uncertain
    assert assessments(future)["read"].validity is ValidityStatus.UNCERTAIN
