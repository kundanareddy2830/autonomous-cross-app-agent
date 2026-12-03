"""Sequential Module 18 development comparisons. There is no held-out input option."""

from argparse import ArgumentParser
from csv import DictWriter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from baselines.controllers import Baseline, execute_once
from baselines.paired import write_paired
from experiments.development_cases import development_cases
from experiments.development_pilot import POLICIES, run_case
from experiments.ppae_v2_cases import perform, scenarios
from experiments.ppae_v2_legacy import driver


def _json(path: Path, data: object) -> None:
    def encode(item):
        if isinstance(item, (set, frozenset)):
            return sorted(item)
        raise TypeError(type(item))

    path.write_text(json.dumps(data, sort_keys=True, indent=2, default=encode) + "\n", encoding="utf-8")


def _csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = DictWriter(stream, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run(output: Path, *, seed: int) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    raw = []
    variants = (
        ("fixed", "fixed", True, True),
        ("greedy", "greedy", True, True),
        ("goal", "goal", True, True),
        ("goal-no-repair", "goal", False, True),
        ("goal-no-reconciliation", "goal", True, False),
        ("goal-neither-capability", "goal", False, False),
    )
    for scenario in scenarios():
        for name, selector, repairs, receipts in variants:
            raw.append({"variant": name, **perform(scenario, selector, repairs=repairs, reconciliation=receipts)})
    _json(output / "prototype-runs.json", raw)
    _csv(output / "prototype-runs.csv", [{k: v for k, v in row.items() if k not in {"trace", "effects"}} for row in raw])

    traces = []
    case_results = []
    policies = (
        *(item for item in POLICIES if item.id in {"P1", "B5"}),
        *(Baseline(f"legacy-{mode}", f"Same-capability {mode}", execute_once, driver(mode, traces))
          for mode in ("fixed", "greedy", "goal")),
    )
    for case in development_cases(seed):
        with TemporaryDirectory(prefix="ppae-v2-dev-") as directory:
            case_results.append(run_case(Path(directory), case, policies).result)
        print(f"Development case {case.scenario.id} complete", flush=True)
    write_paired(tuple(case_results), json_path=output / "existing-dev-pairs.json",
                 csv_path=output / "existing-dev-pairs.csv")
    _json(output / "existing-dev-candidates.json", traces)
    legacy = {}
    for policy in policies:
        rows = [next(row.result for row in case.runs if row.baseline == policy.id) for case in case_results]
        legacy[policy.id] = {
            "runs": len(rows), "goals": sum(row.metrics.end_to_end_success for row in rows),
            "calls": sum(row.metrics.tool_calls for row in rows),
            "duplicate_effects": sum(row.metrics.duplicate_external_effects for row in rows),
            "unsafe_effect_attempts": sum(row.metrics.unsafe_external_attempts for row in rows),
            "interventions": sum(row.metrics.interventions for row in rows),
        }
    totals = {}
    for name, *_ in variants:
        rows = [r for r in raw if r["variant"] == name]
        totals[name] = {
            "runs": len(rows), "goals": sum(row["success"] for row in rows), "calls": sum(row["calls"] for row in rows),
            "interventions": sum(row["intervention"] for row in rows),
            "duplicate_effects": sum(row["duplicate_effects"] for row in rows),
        }
    summary = {
        "split": "development_only", "existing_seed": seed, "prototype": totals, "existing": legacy,
        "elapsed_seconds": round(perf_counter() - started, 3),
    }
    _json(output / "summary.json", summary)
    return summary


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(run(args.output_directory, seed=args.seed), indent=2))


if __name__ == "__main__":
    main()
