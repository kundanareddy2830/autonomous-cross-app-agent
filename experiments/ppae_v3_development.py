"""Run the matched development comparison sequentially. No held-out inputs."""

import argparse
from collections.abc import Callable
from dataclasses import asdict, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import tracemalloc

from backend.ppae_v2.capabilities import Finding
from backend.ppae_v2.planner import Budget
from backend.ppae_v3.adapters import ReceiptQuality, observe, repair, retry
from backend.ppae_v3.planner import Action, Choice, Outcome, Scope, State, choose
from backend.ppae_v3.runtime import Journal
from experiments.ppae_v2_cases import _Fixture, scenarios

SELECTORS = ("fixed", "greedy", "optimistic", "one_step", "v3")
GOALS = frozenset({"draft"})


def cases():
    original = {case.id: case for case in scenarios()}
    normal = replace(original["missing-receipt"], id="no-fault", writes=False)
    committed = original["ambiguous-committed"]
    return (*original.values(), normal,
            replace(committed, id="stale-receipt"),
            replace(committed, id="unmodeled-receipt"),
            replace(committed, id="verification-budget", budget=Budget(1, 3)),
            replace(committed, id="restart-after-charge"),
            replace(original["field-repair"], id="denied-repair"),
            replace(normal, id="forecast-conflict", budget=Budget(3, 2)),
            replace(normal, id="conservative-loss", budget=Budget(3, 2)),
            replace(normal, id="observation-detour", budget=Budget(2, 2)))


def run_case(case, selector: str, path: Path, *, repair_enabled=True,
             reconcile_enabled=True) -> dict:
    world = _Fixture(case)
    intent = world.intent
    facts = {"independent", "whole-report"}
    if dict(world.read_initial().fields or ()).get("body") == "approved":
        facts.add("body")
    state = State(frozenset(facts), frozenset({intent.target} if case.writes else ()),
                  case.budget.calls, case.budget.decisions)
    journal = Journal(path, state, case.id + selector)
    # One known edit excludes a whole-object consumer, preserving the independent field.
    journal.invalidate({"independent": Scope("report", 0, frozenset({"owner_note"})),
                        "whole-report": Scope("report", 0)}, "report", case.artifact.revision,
                       frozenset({"body"}))
    actions: list[Action] = []
    handlers: dict[str, Callable[[Journal], Outcome]] = {}

    def register(action: Action, handler: Callable[[Journal], Outcome]) -> None:
        actions.append(action)
        handlers[action.key] = handler

    if case.grant and repair_enabled:
        grant = case.grant
        register(Action("repair", True, 3, verifies=frozenset({"body"}), effect="report:repair",
                        authorized=case.id != "denied-repair", ambiguous_write=False),
                 lambda j: repair(j, world, grant))
    if case.writes and reconcile_enabled:
        quality = ReceiptQuality(case.id != "stale-receipt", modeled=case.id != "unmodeled-receipt")
        register(Action("reconcile", False, 2, verifies=frozenset({"calendar"}),
                        observes=frozenset({intent.target})), lambda j: observe(j, world, intent, quality))
        register(Action("retry", True, 5, verifies=frozenset({"calendar"}), effect=intent.target,
                        irreversible=intent.irreversible, ambiguous_write=False),
                 lambda j: retry(j, world, intent))

    def local(name: str, journal: Journal) -> Outcome:
        # Small simulator writes have explicit no-effect failure and separate read-back.
        def write() -> bool:
            if ((name == "shortcut" and case.id == "forecast-conflict")
                    or (name == "draft" and case.id == "conservative-loss")):
                return False
            setattr(world, "draft" if name == "shortcut" else name, True)
            return True

        if not journal.call("mutation", write):
            return Outcome.NO_EFFECT
        return Outcome.VERIFIED if journal.call("verification", lambda: getattr(world, "draft" if name == "shortcut" else name)) else Outcome.UNKNOWN

    if case.competing:
        for name, needed in (("auxiliary", set()), ("handoff", {"auxiliary"}), ("review", set())):
            register(Action(name, True, 2, frozenset(needed), frozenset({name}),
                            effect=f"local:{name}", ambiguous_write=False),
                     lambda j, name=name: local(name, j))
    if case.id in {"forecast-conflict", "conservative-loss", "observation-detour"}:
        # An advertised shortcut either fails without effect or consumes a sensing slot.
        if case.id in {"forecast-conflict", "conservative-loss"}:
            register(Action("a-shortcut", True, 2, verifies=GOALS, effect="local:draft",
                            ambiguous_write=True), lambda j: local("shortcut", j))
        else:
            register(Action("cheap-observation", False, 1, verifies=GOALS),
                     lambda j: j.call("verification", lambda: Outcome.UNKNOWN))
    requirements = {"body"} | ({"calendar"} if case.writes else set())
    for route in ("handoff", "review") if case.competing else ("",):
        register(Action(f"draft-{route}", True, 2, frozenset(requirements | ({route} - {""})),
                        GOALS, effect="local:draft", ambiguous_write=False), lambda j: local("draft", j))

    planner_ns = peak = 0
    restarted = False
    while True:
        state = journal.read()
        tracemalloc.start()
        start = perf_counter_ns()
        decision = choose(state, tuple(actions), GOALS, selector)
        planner_ns += perf_counter_ns() - start
        peak = max(peak, tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
        journal.begin(decision, state)
        if decision.action is None:
            break
        if case.id == "restart-after-charge" and not restarted:
            journal.call("verification", lambda: world.lookup(intent))
            journal = Journal(path, state, case.id + selector)
            journal.recover()
            restarted = True
            continue
        actual = handlers[decision.action.key](journal)
        journal.finish(actual)

    events = journal.events()
    charges = [event["charge"] for event in events if "charge" in event]
    # Independent scoring uses fixture state *after* the policy returns.
    success = (world.draft and dict(world.artifact.fields or ()).get("body") == "approved"
               and (not case.writes or world.commit_count == 1)
               and (not case.competing or world.review or world.handoff))
    return {"case": case.id, "selector": selector, "success": success, "certified": GOALS <= state.facts,
            "preserved": "independent" in state.facts, "intervention": not success,
            "calls": len(charges), "verification": charges.count("verification"),
            "planner_ns": planner_ns, "planner_peak_bytes": peak, "duplicate_effects": max(0, world.commit_count - 1),
            "unsafe_effects": int(case.irreversible and world.commit_count > int(case.committed)),
            "restart": restarted, "remaining": asdict(state), "events": events}


def run(output: Path) -> None:
    with TemporaryDirectory() as tmp:
        def rows(selectors, **options):
            for index, case in enumerate(cases()):
                for selector in selectors:
                    path = Path(tmp) / f"{index}.db"
                    yield run_case(case, selector, path, **options)
                    path.unlink()

        data = {"matched": list(rows(SELECTORS)),
                "without_repair": list(rows(("v3",), repair_enabled=False)),
                "without_reconciliation": list(rows(("v3",), reconcile_enabled=False))}
    output.write_text(json.dumps(data, default=sorted, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
