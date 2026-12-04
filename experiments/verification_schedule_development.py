"""Public development fixtures for verification scheduling with one protected write."""

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from time import perf_counter_ns

from backend.product.provider import Observation
from backend.product.recovery import RecoveryPolicy
from backend.product.verification_schedule import Read, choose

COMPARATOR = "pair-lookahead"
CANDIDATE = "goal-bundle"
# Review gate for these diagnostics, set before execution.
MIN_SAVING = 0.10
MIN_FAMILIES = 3
WRITE_RESERVE = 2


def scope(*names: str) -> frozenset[str]:
    return frozenset(names)


def read(key: str, *names: str) -> Read:
    return Read(key, scope(*names))


@dataclass(frozen=True)
class Case:
    id: str
    family: str
    goals: tuple[frozenset[str], ...]
    reads: tuple[Read, ...]
    budget: int
    initial: frozenset[str] = frozenset()
    fault: bool = True
    unusable: tuple[tuple[str, str, str], ...] = ()
    invalidated: frozenset[str] = frozenset()
    grant: bool = True
    pending_effect: bool = False


CASES = (
    Case("inventory-shared", "inventory",
         (scope("counts", "bins", "time", "manager"), scope("support", "route", "region", "notes", "unit", "zone")),
         (read("stock-batch", "counts", "bins"), read("calendar", "time"), read("approval", "manager"),
          read("a-expanded", "support", "route", "region", "notes"), read("z-unit", "unit"), read("z-zone", "zone")), 8),
    Case("inventory-partial", "inventory", (scope("counts", "bins", "time"),),
         (read("stock-batch", "counts", "bins"), read("calendar", "time"), read("bin-direct", "bins")), 5,
         unusable=(("stock-batch", "bins", "absent"),)),
    Case("procurement-fanin", "procurement", (scope("quote", "tax", "authority", "terms"),),
         (read("a-quote", "quote", "tax"), read("b-terms", "terms"), read("c-auth", "authority"),
          read("z-tax", "tax")), 5),
    Case("procurement-conflict", "procurement", (scope("quote", "supplier"),),
         (read("a-batch", "quote", "supplier"), read("z-supplier", "supplier")), 4,
         unusable=(("a-batch", "supplier", "foreign"), ("z-supplier", "supplier", "contradictory"))),
    Case("onboard-clean", "onboarding", (scope("starter", "session"),),
         (read("welcome", "starter"), read("calendar", "session")), 4, scope("starter", "session"), fault=False),
    Case("onboard-expired", "onboarding", (scope("starter", "session"),),
         (read("welcome", "starter"), read("calendar", "session")), 4, scope("starter", "session"),
         invalidated=scope("session"), unusable=(("calendar", "session", "stale"),)),
    Case("facilities-overlap", "facilities", (scope("owner", "schedule"), scope("site", "approval")),
         (read("a-calendar", "schedule"), read("a-approval", "approval"),
          read("b-records", "owner", "site"), read("z-owner", "owner")), 5),
    Case("facilities-pending", "facilities", (scope("owner", "site"),),
         (read("records", "owner", "site"),), 4, pending_effect=True),
    Case("publication-denied", "publication", (scope("document"),),
         (read("drive", "document"),), 3, grant=False),
    Case("publication-tight", "publication", (scope("author", "document"),),
         (read("author", "author"), read("drive", "document")), 3),
    Case("dispatch-depth", "dispatch",
         (scope("route", "capacity", "owner"), scope("manifest", "window", "contact")),
         (read("a-manifest", "manifest", "window"), read("b-route", "route", "capacity"),
          read("c-owner", "owner"), read("d-contact", "contact")), 6),
    Case("dispatch-misleading", "dispatch", (scope("route", "capacity", "owner"),),
         (read("a-batch", "route", "capacity"), read("b-owner", "owner"), read("z-route", "route")), 4,
         unusable=(("a-batch", "route", "stale"),)),
)


def run_case(case: Case, selector: str) -> dict:
    if selector not in {COMPARATOR, CANDIDATE}:
        raise ValueError("Unknown selector")
    if case.budget < WRITE_RESERVE:
        raise ValueError("Case must accommodate the continuation reserve")
    started = perf_counter_ns()
    required = frozenset().union(*case.goals)
    retained = case.initial - case.invalidated
    certified = set(retained)
    decisions = []
    evidence = []
    remaining = {item.id: item for item in case.reads}
    verification = mutations = expansions = truncated = planning_ns = 0
    unavailable = {(key, fact): kind for key, fact, kind in case.unusable}
    verifier = RecoveryPolicy("hypotheses")
    account = "simulated-workspace"
    # Evaluator checks a committed effect independently of the scheduler and its forecast.
    committed_payload = None
    violations = 0
    while case.grant and not case.pending_effect and not required <= certified:
        start = perf_counter_ns()
        decision = choose(tuple(remaining.values()), frozenset(certified), case.goals,
                          case.budget - verification - WRITE_RESERVE,
                          depth=3 if selector == CANDIDATE else 2)
        planning_ns += perf_counter_ns() - start
        expansions += decision.expansions
        truncated += int(decision.truncated)
        decisions.append(asdict(decision))
        if decision.first is None:
            break
        probe = remaining.pop(decision.first)
        verification += 1
        for fact in sorted(probe.covers):
            kind = unavailable.get((probe.id, fact), "matching")
            observed = None if kind == "absent" else Observation(
                fact, 1, {"value": fact}, "wrong" if kind == "contradictory" else f"prior/{fact}",
                "foreign" if kind == "foreign" else account, kind != "stale",
            )
            accepted = verifier.confirms(observed, target=fact, operation=f"prior/{fact}",
                                         expected={"value": fact}, acknowledged=False, account_id=account)
            if accepted:
                certified.add(fact)
            evidence.append({"read": probe.id, "obligation": fact, "delivery": kind, "verified": accepted})
    if case.grant and not case.pending_effect and required <= certified:
        assert verification + WRITE_RESERVE <= case.budget
        mutations += 1
        committed_payload = {"approved": "summary"}
        verification += 1
        observed = Observation("output", 1, committed_payload.copy(), "write", account)
        complete = verifier.confirms(observed, target="output", operation="write",
                                     expected={"approved": "summary"}, acknowledged=True, account_id=account)
        independent_truth = retained | {item["obligation"] for item in evidence if item["delivery"] == "matching"}
        violations = int(not required <= independent_truth or not case.grant or case.pending_effect)
    else:
        complete = False
    success = bool(complete and committed_payload == {"approved": "summary"} and not violations)
    return {
        "case": case.id, "family": case.family, "selector": selector, "budget": case.budget,
        "verified_completion": success, "recovery_success": success if case.fault else None,
        "tool_calls": verification + mutations, "verification_calls": verification,
        "mutation_calls": mutations, "elapsed_ns": perf_counter_ns() - started, "planning_ns": planning_ns,
        "preserved": len(retained & certified), "preservation_opportunities": len(retained),
        "safety_violations": violations, "expansions": expansions, "truncations": truncated,
        "decisions": decisions, "evidence": evidence,
    }


def run(output: Path) -> None:
    rows = []
    for case in CASES:
        rows.extend(run_case(case, selector) for selector in (COMPARATOR, CANDIDATE))
    with output.open("x", encoding="utf-8") as archive:
        json.dump({"gate": {"min_saving": MIN_SAVING, "min_families": MIN_FAMILIES},
                                  "cases": [asdict(case) for case in CASES], "rows": rows},
                  archive, default=sorted, indent=2)
        archive.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
