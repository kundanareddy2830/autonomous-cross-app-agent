"""Compare offline controllers on a controlled report-edit scenario."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.environments.simulated.catalog import simulator_registry
from backend.state.schemas import ArtifactLocator, ExecutionSetup
from baselines.paired import run_paired, write_paired
from experiments.fault_demo import REPORT, changed_report_scenario
from experiments.recovery_demo import review_plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--output-directory", type=Path, help="Existing directory for paired.json and paired.csv")
    options = parser.parse_args()
    registry = simulator_registry()
    grants = frozenset(grant for spec in registry.specifications() for grant in spec.required_authorizations)
    setup = ExecutionSetup(external_artifacts=(ArtifactLocator(app="drive", object_id=REPORT),))
    with TemporaryDirectory(prefix="ppae-paired-demo-") as directory:
        cases = run_paired(
            Path(directory), tuple(changed_report_scenario(seed) for seed in (options.seed or [0, 7])),
            review_plan(registry), setup, grants=grants,
        )
    if options.output_directory is not None:
        write_paired(
            cases, json_path=options.output_directory / "paired.json",
            csv_path=options.output_directory / "paired.csv",
        )
    for case in cases:
        for run in case.runs:
            if run.result is None:
                print(f"{case.seed} {run.baseline} unavailable: {run.unavailable_reason}")
                continue
            metrics = run.result.metrics
            print(f"{case.seed} {run.baseline} success={metrics.end_to_end_success} "
                  f"calls={metrics.tool_calls} retained={metrics.retained_valid_progress}")
        for comparison in case.comparisons:
            if comparison.p1_worse_on or comparison.issues:
                print(f"{case.seed} P1 vs {comparison.baseline} "
                      f"worse={comparison.p1_worse_on} issues={comparison.issues}")


if __name__ == "__main__":
    main()
