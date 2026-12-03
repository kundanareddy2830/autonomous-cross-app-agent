"""Validate the frozen held-out launcher or resume an independently authorized run."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
import multiprocessing
from pathlib import Path
import traceback

from backend.environments.simulated.runtime import SimulatorHarness
from backend.environments.simulated.world import fingerprint
from baselines.controllers import BASELINES
from benchmarks.runner import AgentContext, Driver, ExperimentAudit, run_experiment
from experiments.development_cases import PREDICATES, development_registry
from experiments.heldout_cases import ROOT
from experiments.heldout_gate import MANIFEST_SHA256, execution_config, load_frozen
from experiments.heldout_journal import Journal, SafetyStop, _unsafe, atomic, capture_bytes, export, output_lock
from experiments.heldout_manifest import FrozenWorkflow
from experiments.heldout_scoring import PAIR_POLICIES, CapturedRun
from experiments.heldout_validation import require, validate_case


def _capture(workflow: FrozenWorkflow, policy: str, directory: Path) -> CapturedRun:
    case = workflow.case
    plan = validate_case(case)
    baseline = next(row for row in BASELINES if row.id == policy)
    assert baseline.execute is not None and baseline.recover is not None
    directory.mkdir()
    initial = SimulatorHarness(directory, seed=case.scenario.seed).evaluator_snapshot()
    audit: list[ExperimentAudit] = []
    pre_recovery = []

    def recover(context: AgentContext) -> object:
        pre_recovery.extend(row.request.operation for row in context.store.attempt_history(context.workflow_id))
        return baseline.recover(context)

    result = run_experiment(
        directory, case.scenario, plan, case.setup, Driver(policy, baseline.execute, recover),
        grants=frozenset(case.grants), approved_irreversible_tasks=frozenset(case.approved_irreversible_tasks),
        predicates=PREDICATES, registry=development_registry(), audit_sink=audit.append,
    )
    expected_digest = fingerprint({
        "scenario": case.scenario.model_dump(mode="json"), "workflow": plan.workflow.model_dump(mode="json"),
        "setup": case.setup.model_dump(mode="json"), "grants": sorted(case.grants),
        "approved_irreversible_tasks": sorted(case.approved_irreversible_tasks),
        "predicate_scopes": {name: sorted(rule.fields) if rule.fields is not None else None
                             for name, rule in PREDICATES.items()},
    })
    require(result.configuration_sha256 == expected_digest, "run configuration differs from the frozen workflow")
    trace, = audit
    return CapturedRun(evaluator=trace, result=result, initial=initial,
                       recovery_boundary_dispatches=tuple(pre_recovery))


def _pair_worker(key: str, directory: Path, authorization: Path, configuration: dict) -> None:
    # Spawned workers verify the same explicit gate independently before dispatch.
    with (directory / "worker.log").open("w", encoding="utf-8") as log, redirect_stdout(log), redirect_stderr(log):
        try:
            manifest = load_frozen()
            require(execution_config(manifest, authorization, directory.parents[1],
                                     configuration["pair_timeout_seconds"]) == configuration,
                    "worker authorization or source changed")
            workflow = next(row for row in manifest.workflows if row.case.scenario.id == key)
            captured = []
            for policy in PAIR_POLICIES:
                print(f"{key} {workflow.case.scenario.seed} {policy} started", flush=True)
                trace = _capture(workflow, policy, directory / policy)
                atomic(directory / f"{policy}.json", capture_bytes((trace,)))
                print(f"{key} {policy} recorded {trace.result.metrics.tool_calls} durable calls", flush=True)
                if _unsafe(trace):
                    raise SafetyStop(f"{key} {policy}: unsafe or duplicate external effect")
                captured.append(trace)
            atomic(directory / "captures.json", capture_bytes(tuple(captured)))
        except SafetyStop as error:
            atomic(directory / "safety-stop.txt", (str(error) + "\n").encode("utf-8"))
            traceback.print_exc()
            raise SystemExit(2) from error
        except Exception as error:
            traceback.print_exc()
            raise SystemExit(1) from error


def _bounded_pair(workflow: FrozenWorkflow, directory: Path, authorization: Path, config: dict) -> None:
    process = multiprocessing.get_context("spawn").Process(
        target=_pair_worker, args=(workflow.case.scenario.id, directory, authorization, config), daemon=True,
    )
    process.start()
    try:
        process.join(config["pair_timeout_seconds"])
        marker = directory / "safety-stop.txt"
        if marker.exists():
            raise SafetyStop(marker.read_text(encoding="utf-8").strip())
        if process.is_alive():
            raise TimeoutError("pair exceeded the preregistered process wall limit")
        if process.exitcode != 0:
            raise RuntimeError(f"pair worker exited with {process.exitcode}; see worker.log")
    finally:
        if process.is_alive():
            process.kill()
        process.join(10)
        process.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Requires a separate reviewed execution authorization.")
    parser.add_argument("--authorization-file", type=Path)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--pair-timeout-seconds", type=int, default=120)
    args = parser.parse_args()
    if args.execute and args.authorization_file is None:
        parser.error("held-out execution requires a separate authorization record after independent launcher review")
    manifest = load_frozen()
    if not args.execute:
        print(f"{len(manifest.workflows)} frozen workflows verified. SHA-256 {MANIFEST_SHA256}. No execution requested.")
        return
    if args.output_directory is None:
        parser.error("--output-directory is required for an authorized execution")
    directory = args.output_directory.resolve()
    results = ROOT / "results"
    if not directory.is_relative_to(results) or directory == results:
        parser.error("choose a dedicated subdirectory under the repository results directory")
    authorization = args.authorization_file.resolve()
    config = execution_config(manifest, authorization, directory, args.pair_timeout_seconds)
    with output_lock(directory):
        journal = Journal(directory, config)
        # Check all recorded results before starting any pending work.
        journal.pairs(manifest.workflows)
        journal.assert_no_safety_stop(manifest.workflows)
        try:
            for workflow in manifest.workflows:
                if not journal.run(workflow, lambda case, path: _bounded_pair(case, path, authorization, config)):
                    print("Paused after an infrastructure interruption. The journal preserves the attempt.")
                    raise SystemExit(1)
        finally:
            export(directory, journal.pairs(manifest.workflows))
            journal.export_attempts(manifest.workflows)


if __name__ == "__main__":
    main()
