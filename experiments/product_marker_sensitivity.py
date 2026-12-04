"""Run the review's marker sensitivity controls without modifying earlier exports."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.product_recovery_development import CALENDAR, POLICIES, Case, run_case


CASES = (
    Case("matching", goal=CALENDAR),
    Case("missing", goal=CALENDAR, read="unmarked"),
    Case("known-stale", goal=CALENDAR, read="known-stale"),
    Case("contradictory", goal=CALENDAR, read="wrong"),
    Case("wrong-account", goal=CALENDAR, read="wrong-account"),
    Case("replaced", goal=CALENDAR, edit="replacement", read="unmarked"),
    Case("known-copy", goal=CALENDAR, edit="replacement", read="copy-detected"),
    Case("undetectable-copy", goal=CALENDAR, edit="replacement", read="copied"),
)


def run(output: Path) -> None:
    with TemporaryDirectory(prefix="marker-sensitivity-") as directory:
        results = {name: [run_case(Path(directory) / f"{name}-{case.name}", case, policy)
                          for case in CASES] for name, policy in POLICIES.items()}
    output.write_text(json.dumps({"cases": [asdict(case) for case in CASES], "results": results},
                                 separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
