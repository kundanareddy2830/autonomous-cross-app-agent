"""Add the two original-evidence arms to the archived published comparison."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.commit_witness_development import CASES, run_case
from experiments.published_recovery_comparison import (
    ARMS, LIMBO_REVISION, LimboPort, VerifyWaitRuntime, load_guard, summarize,
)

BASELINES = ("limbo-guard-original-evidence", "zhu-verify-wait-original-evidence")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limbo", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh output file")
    archived = args.archive.read_bytes()
    previous = json.loads(archived)
    rows = previous["runs"]
    expected = {(case.name, arm) for case in CASES for arm in ARMS}
    if (previous["limbo_revision"] != LIMBO_REVISION or len(rows) != len(expected)
            or {(row["case"], row["method"]) for row in rows} != expected
            or any(row["policy"] != "atomic-witness" for row in rows)):
        parser.error("Archive does not contain the expected completed arms")
    for case in CASES:
        paired = [row for row in rows if row["case"] == case.name]
        if (any(row["family"] != case.family for row in paired)
                or len({row["fired"] for row in paired}) != 1):
            parser.error(f"Archived cases do not match for {case.name}")
    exposure = {row["case"]: row["fired"] for row in rows}
    guard_type = load_guard(args.limbo)
    added = []
    with TemporaryDirectory(prefix="ppae-primary-") as scratch:
        for index, case in enumerate(CASES):
            order = BASELINES if index % 2 == 0 else BASELINES[::-1]
            for method in order:
                bridge = None

                def wrap(port):
                    nonlocal bridge
                    bridge = LimboPort(port, guard_type)
                    return bridge

                options = ({"wrap": wrap} if method == BASELINES[0]
                           else {"runtime_type": VerifyWaitRuntime})
                row = run_case(Path(scratch) / f"{case.name}-{method}", case,
                               "evidence-aware", **options)
                if row["fired"] != exposure[case.name]:
                    raise ValueError(f"Fault exposure differs for {case.name}")
                added.append(dict(row, method=method, guard_trace=bridge.trace if bridge else []))
    summary = summarize(rows + added)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump({"limbo_revision": LIMBO_REVISION, "archive_sha256": sha256(archived).hexdigest(),
                   "reused_arms": ARMS, "summary": summary, "new_runs": added}, output, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
