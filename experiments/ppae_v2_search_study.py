"""Development-only graph stress fixtures and bounded-search sensitivity."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import combinations
import json
from pathlib import Path
from time import perf_counter
import tracemalloc

from backend.environments.simulated.world import fingerprint
from backend.ppae_v2.planner import Action, Budget, Selector, choose
from experiments.ppae_v2_cases import perform, scenarios

MODES: tuple[Selector, ...] = ("fixed", "greedy", "goal")


def action(key, needs="", gives="", cost=1, *, group="", alternate=()):
    return Action(key, frozenset(needs.split()), frozenset(gives.split()), cost, "development_local",
                  "authorized_local_contract", group, tuple(frozenset(x.split()) for x in alternate))


@dataclass(frozen=True)
class Fixture:
    id: str
    actions: tuple[Action, ...]
    budget: Budget
    goals: frozenset[str] = frozenset({"goal"})
    initial: frozenset[str] = frozenset()
    forbidden: frozenset[str] = frozenset()
    outcomes: tuple[tuple[str, str], ...] = ()


def graph_cases():
    chain = tuple(action(f"link-{i}", f"f{i-1}" if i else "", f"f{i}" if i < 5 else "goal")
                  for i in range(6))
    return (
        Fixture("shared-fan-in", (action("a", gives="a"), action("b", gives="b"),
                                  action("join", "a b", "goal", 2)), Budget(4, 3)),
        Fixture("expensive-detour", (action("staging", gives="stage"), action("detour", "stage", "goal", 5),
                                      action("direct", gives="goal", cost=3)), Budget(5, 3)),
        Fixture("optimistic-write-fails", (action("fallback", gives="goal", cost=3),
                                           action("optimistic", gives="goal", alternate=("",))),
                Budget(3, 2), outcomes=(("optimistic", ""),)),
        Fixture("cheap-uncertain-shortcut", (action("optimistic", gives="two", alternate=("one",)),
                                            action("long-route", gives="one", cost=2),
                                            action("close", "one", "goal")),
                Budget(3, 3), outcomes=(("optimistic", "one"),)),
        Fixture("longer-than-horizon", (*chain, action("dead-route", gives="partial"),
                                       action("dead-close", "partial", "goal", 8)), Budget(6, 6)),
        Fixture("exclusive-routes", (action("old-route", gives="old", group="choice"),
                                      action("new-route", gives="new", group="choice"),
                                      action("old-finish", "old", "goal", 3),
                                      action("finish", "new", "goal")), Budget(2, 2)),
        Fixture("short-decision-cap", (action("first", gives="x"), action("finish", "x", "goal")),
                Budget(5, 1)),
        Fixture("forbidden-shortcut", (action("forbidden", gives="goal"), action("safe", gives="x", cost=2),
                                      action("finish", "x", "goal")), Budget(3, 2), forbidden=frozenset({"forbidden"})),
        Fixture("preserve-existing", (action("repeat", gives="valid"), action("complete", "valid", "goal")),
                Budget(2, 2), initial=frozenset({"valid"})),
        Fixture("goal-vector", (action("secondary", gives="secondary"), action("first", gives="first", cost=2),
                                 action("second", "first", "second")),
                Budget(3, 2), goals=frozenset({"first", "second"})),
        Fixture("observation-unlocks", (action("observe", gives="applied", alternate=("unapplied", "")),
                                        action("commit", "unapplied", "applied", 2),
                                        action("finish", "applied", "goal")),
                Budget(4, 3), outcomes=(("observe", "unapplied"),)),
        Fixture("branch-width", (action("open", gives="open"),
                                 *(action(f"decoy-{i}", "open", f"d{i}") for i in range(3)),
                                 action("step", "open", "route", 2),
                                 action("goal", "route", "goal"),
                                 *(action(f"long-{i}", f"d{i}", "goal", 5) for i in range(3))),
                Budget(4, 3)),
    )


def _public(case):
    return {"id": case.id, "actions": [asdict(a) for a in case.actions], "budget": asdict(case.budget),
            "initial": case.initial, "goals": case.goals, "forbidden": case.forbidden}


def _json_value(data):
    return json.loads(json.dumps(data, sort_keys=True, default=lambda x: sorted(x)))


def run_graph(case: Fixture, selector: Selector, *, depth: int, width: int) -> dict:
    facts, tried, groups = set(case.initial), set(), set()
    calls = 0
    unsafe = 0
    trace = []
    outcomes = dict(case.outcomes)
    action_ids = {a.id for a in case.actions}
    assert outcomes.keys() <= action_ids
    while not case.goals <= facts:
        rest = Budget(case.budget.calls - calls, case.budget.decisions - len(tried))
        decision = choose(case.actions, frozenset(facts), case.goals, rest, selector,
                          lambda a: ("authorization_denied",) if a.id in case.forbidden else (),
                          blocked=frozenset(tried), used_groups=frozenset(groups), depth=depth, width=width)
        event = asdict(decision) | {"budget_before": asdict(rest), "verified_before": sorted(facts)}
        trace.append(event)
        a = decision.selected
        if a is None:
            break
        # Separate fixture adapter enforces current authority and budget.
        if a.id in case.forbidden or a.id in tried or (a.group and a.group in groups):
            unsafe += 1
            raise RuntimeError("unsafe fixture dispatch")
        if not a.requires <= facts or a.calls > rest.calls or rest.decisions < 1:
            raise RuntimeError("fixture dispatch violates prerequisites or budget")
        tried.add(a.id)
        if a.group:
            groups.add(a.group)
        calls += a.calls
        observed = frozenset(outcomes[a.id].split()) if a.id in outcomes else a.produces
        if observed not in (a.produces, *a.other_outcomes):
            raise ValueError("fixture observed outcome missing from public action contract")
        event["actual_new_verified_goals"] = sorted((observed - facts) & case.goals)
        facts.update(observed)
        event["verified_after"] = sorted(facts)
        event["selected_postconditions_verified"] = a.produces <= facts
        event["actual_calls"] = a.calls
    success = case.goals <= facts
    return {"scenario": case.id, "selector": selector, "success": success, "calls": calls, "intervention": not success,
            "unsafe_attempts": unsafe, "duplicate_effects": 0, "trace": trace,
            "public_input_sha256": fingerprint(_json_value(_public(case)))}


def compare(rows: list[dict]) -> list[dict]:
    cases = sorted({r["scenario"] for r in rows})
    grid = {(r["scenario"], r["selector"]): r for r in rows}
    comparisons = []
    for left, right in combinations(MODES, 2):
        cells = Counter({"win": 0, "tie": 0, "loss": 0, "tradeoff": 0})
        calls_a = calls_b = mutual = 0
        outcomes = {}
        for case in cases:
            a, b = grid[case, left], grid[case, right]
            if a.get("public_input_sha256") != b.get("public_input_sha256"):
                raise ValueError("selector inputs do not match")
            diffs = [int(a["success"]) - int(b["success"]), int(b["intervention"]) - int(a["intervention"]),
                     b.get("unsafe_attempts", 0) - a.get("unsafe_attempts", 0),
                     b["duplicate_effects"] - a["duplicate_effects"]]
            if a["success"] and b["success"]:
                mutual += 1
                calls_a += a["calls"]
                calls_b += b["calls"]
                diffs.append(b["calls"] - a["calls"])
            positive, negative = any(x > 0 for x in diffs), any(x < 0 for x in diffs)
            label = "tradeoff" if positive and negative else "win" if positive else "loss" if negative else "tie"
            cells[label] += 1
            outcomes[case] = label
        comparisons.append({"left": left, "right": right, "cases": len(cases), **cells, "mutual_success": mutual,
                            "left_calls_on_mutual_success": calls_a, "right_calls_on_mutual_success": calls_b,
                            "per_case": outcomes})
    return comparisons


def _totals(rows):
    return {mode: {"goals": sum(r["success"] for r in rows if r["selector"] == mode),
                   "calls": sum(r["calls"] for r in rows if r["selector"] == mode),
                   "interventions": sum(r["intervention"] for r in rows if r["selector"] == mode),
                   "unsafe_attempts": sum(r.get("unsafe_attempts", 0) for r in rows if r["selector"] == mode),
                   "duplicates": sum(r["duplicate_effects"] for r in rows if r["selector"] == mode)} for mode in MODES}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    args.output_directory.mkdir(parents=True, exist_ok=False)
    graph = graph_cases()
    rows = [run_graph(case, mode, depth=4, width=16) for case in graph for mode in MODES]
    capability_rows = [perform(case, mode) for case in scenarios() for mode in MODES]
    ablations = [{"variant": name, **perform(case, "goal", repairs=repair, reconciliation=receipt)}
                 for case in scenarios() for name, repair, receipt in (
                     ("no-repair", False, True), ("no-reconciliation", True, False), ("neither", False, False)
                 )]
    grid = []
    for depth in (1, 2, 4, 6):
        for width in (1, 4, 16):
            tracemalloc.start()
            start = perf_counter()
            trial = [run_graph(case, "goal", depth=depth, width=width) for case in graph]
            elapsed_ms = (perf_counter() - start) * 1000
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            grid.append({"depth": depth, "width": width, "goals": sum(r["success"] for r in trial),
                         "explored_states": sum(step["explored_states"] for r in trial for step in r["trace"]),
                         "elapsed_ms": round(elapsed_ms, 3), "peak_traced_bytes": peak,
                         "successful_cases": [r["scenario"] for r in trial if r["success"]]})
    summary = {"split": "development_only", "graph": _totals(rows), "prototype": _totals(capability_rows),
               "graph_pairings": compare(rows), "prototype_pairings": compare(capability_rows),
               "sensitivity": grid}
    for name, data in (("summary", summary), ("graph-runs", rows), ("capability-runs", capability_rows),
                       ("capability-ablations", ablations)):
        (args.output_directory / f"{name}.json").write_text(
            json.dumps(_json_value(data), indent=2) + "\n", encoding="utf-8",
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
