"""Run one controlled fault scenario and optionally export its JSON and CSV."""

import argparse
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from backend.environments.simulated.catalog import simulator_registry
from backend.environments.simulated.world import provider_id
from backend.ppae.recovery import RecoveryController
from backend.ppae.validity import ValidityAnalyzer
from backend.state.schemas import ArtifactLocator, ExecutionSetup
from benchmarks.runner import AgentContext, Driver, ExperimentResult, run_experiment, write_results
from benchmarks.scenarios import (
    AllowedEffect, ArtifactCriterion, ProbeSpec, Scenario, ScheduledFault, TaskCriterion, Trigger,
)
from experiments.recovery_demo import EDITED_REPORT, REPORT, review_plan

MEETING_ID = provider_id("calendar", "quarterly-meeting")
SUMMARY_ID = provider_id("python", f"summary:{REPORT}")


def changed_report_scenario(seed: int = 0) -> Scenario:
    generator = Random(seed)
    original_total = sum(generator.randrange(100, 999) for _ in range(3))
    report = ArtifactCriterion(app="drive", object_id=REPORT, fields={"title": "Quarterly sales"})
    meeting = ArtifactCriterion(app="calendar", object_id=MEETING_ID, fields={"status": "scheduled"})
    summary = ArtifactCriterion(app="python", object_id=SUMMARY_ID, fields={"total": 60})
    return Scenario(
        id="report-edit", seed=seed,
        faults=(ScheduledFault(
            id="external-report-edit", kind="external_modify",
            trigger=Trigger(phase="checkpoint", checkpoint="after_execution"),
            artifact_id=REPORT, fields={"text": EDITED_REPORT},
        ),),
        goal=(meeting, summary),
        tasks=(
            TaskCriterion(task_id="read", final=(report,)),
            TaskCriterion(task_id="meeting", final=(meeting,)),
            TaskCriterion(task_id="summarize", final=(summary,), before_disruption=(
                ArtifactCriterion(app="python", object_id=SUMMARY_ID, fields={"total": original_total}),
            )),
        ),
        allowed_effects=(AllowedEffect(tool="calendar.create", target=f"sim/calendar.create/{MEETING_ID}"),),
        verification_probes=(ProbeSpec(app="drive", object_id=REPORT),),
    )


def execute(context: AgentContext) -> object:
    return context.executor.run(context.workflow_id)


def recover(context: AgentContext) -> object:
    analyzer = ValidityAnalyzer(context.store, context.verifier, registry=simulator_registry())
    return RecoveryController(context.store, analyzer, context.executor).run(context.workflow_id)


def run_demo(directory: Path, *, seed: int = 0) -> ExperimentResult:
    registry = simulator_registry()
    grants = frozenset(grant for spec in registry.specifications() for grant in spec.required_authorizations)
    return run_experiment(
        directory, changed_report_scenario(seed), review_plan(registry),
        ExecutionSetup(external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),)),
        Driver("ppae-demo", execute, recover), grants=grants,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output-directory", type=Path, help="Existing directory for experiment.json and experiment.csv")
    options = parser.parse_args()
    with TemporaryDirectory(prefix="ppae-fault-demo-") as directory:
        result = run_demo(Path(directory), seed=options.seed)
    if options.output_directory is not None:
        write_results(
            (result,), json_path=options.output_directory / "experiment.json",
            csv_path=options.output_directory / "experiment.csv",
        )
    print(result.metrics.model_dump_json(indent=2))
