"""Bounded search over declared recovery actions and conditional task progress."""

from dataclasses import dataclass
from typing import Callable, Literal

Selector = Literal["fixed", "greedy", "goal"]


@dataclass(frozen=True)
class Action:
    id: str
    requires: frozenset[str]
    produces: frozenset[str]
    calls: int
    capability: str
    safety: str
    group: str = ""
    other_outcomes: tuple[frozenset[str], ...] = ()


@dataclass(frozen=True)
class Budget:
    calls: int
    decisions: int


@dataclass(frozen=True)
class Candidate:
    action: Action
    rejection: tuple[str, ...]
    goal_ancestry: tuple[str, ...]
    reachable_dependents: tuple[str, ...]
    estimated_downstream_calls: int | None
    conditional_goals: tuple[str, ...] = ()


@dataclass(frozen=True)
class Choice:
    selected: Action | None
    candidates: tuple[Candidate, ...]
    sequence: tuple[str, ...]
    verified_goals: tuple[str, ...]
    conditional_goals: tuple[str, ...]
    forecast_assumptions: tuple[str, ...]
    forecast_complete_if_assumptions_hold: bool
    reason: str
    explored_states: int


def choose(
    actions: tuple[Action, ...], verified: frozenset[str], goals: frozenset[str],
    budget: Budget, selector: Selector, guard: Callable[[Action], tuple[str, ...]], *,
    blocked: frozenset[str] = frozenset(), depth: int = 4, width: int = 16,
    used_groups: frozenset[str] = frozenset(),
) -> Choice:
    if (not 1 <= depth <= 8 or not 1 <= width <= 64 or len(actions) > 128
            or len({a.id for a in actions}) != len(actions) or any(a.calls <= 0 for a in actions)):
        raise ValueError("invalid bounded search inputs")
    if selector not in {"fixed", "greedy", "goal"}:
        raise ValueError("unknown recovery selector")
    if budget.calls < 0 or budget.decisions < 0:
        raise ValueError("negative recovery budget")
    guards = {a.id: guard(a) for a in actions}
    ancestors = goals - verified
    while True:
        expanded = ancestors | frozenset(
            fact for a in actions if any(outcome & ancestors for outcome in (a.produces, *a.other_outcomes))
            and not guards[a.id] for fact in a.requires
        )
        if expanded == ancestors:
            break
        ancestors = expanded

    candidates = []
    for a in actions:
        possible_facts = a.produces.union(*a.other_outcomes)
        reasons = list(guards[a.id])
        if a.id in blocked:
            reasons.append("already_attempted")
        if a.group and a.group in used_groups:
            reasons.append("exclusive_group_already_attempted")
        if not a.requires <= verified:
            reasons.append("unverified_dependencies")
        if a.calls > budget.calls or budget.decisions < 1:
            reasons.append("budget")
        if possible_facts <= verified:
            reasons.append("no_new_verified_fact")
        if not possible_facts & ancestors:
            reasons.append("outside_goal_ancestry")
        reach = set(possible_facts) - verified
        dependents = set()
        while True:
            next_actions = tuple(item for item in actions if item.id != a.id and item.id not in dependents
                                 and not guards[item.id] and item.id not in blocked
                                 and not (item.group and item.group in used_groups | {a.group})
                                 and item.requires & reach and item.requires <= verified | reach)
            if not next_actions:
                break
            for item in next_actions:
                dependents.add(item.id)
                reach.update(item.produces.union(*item.other_outcomes))
        candidates.append(Candidate(a, tuple(reasons), tuple(sorted(possible_facts & ancestors)),
                                    tuple(sorted(dependents)), None))

    feasible = [c.action for c in candidates if not c.rejection]
    if not feasible:
        return Choice(None, tuple(candidates), (), tuple(sorted(verified & goals)), (), (),
                      goals <= verified, "no_safe_progress", 0)
    # Search each feasible first action with the same bound. Projected facts are
    # hypotheses only. The caller rechecks observations and executes one action.
    def rank(node):
        facts, spent, sequence, _ = node
        return (-len(goals & facts), -len(ancestors & facts), spent, len(sequence), sequence)

    projections = {}
    explored = 0
    for first in feasible:
        groups = used_groups | ({first.group} if first.group else set())
        best = (verified | first.produces, first.calls, (first.id,), groups)
        frontier = [best]
        for _ in range(1, min(depth, budget.decisions)):
            possible = {}
            for facts, spent, sequence, used in frontier:
                for a in actions:
                    if (guards[a.id] or a.id in blocked or a.id in sequence or a.group and a.group in used
                            or not a.requires <= facts or a.produces <= facts or not a.produces & ancestors
                            or spent + a.calls > budget.calls):
                        continue
                    node = (facts | a.produces, spent + a.calls, (*sequence, a.id),
                            used | ({a.group} if a.group else set()))
                    # Retain operation and group constraints when deduplicating.
                    key = node[0], frozenset(node[2]), node[3]
                    if key not in possible or rank(node) < rank(possible[key]):
                        possible[key] = node
                    explored += 1
            frontier = sorted(possible.values(), key=rank)[:width]
            if not frontier:
                break
            best = min(best, frontier[0], key=rank)
        projections[first.id] = best
    if selector == "fixed":
        selected, reason = feasible[0], "first_feasible"
    elif selector == "greedy":
        selected, reason = min(feasible, key=lambda a: (a.calls, a.id)), "least_immediate_calls"
    else:
        selected, reason = min(feasible, key=lambda a: rank(projections[a.id])), "bounded_goal_coverage"
    facts, spent, sequence, _ = projections[selected.id]
    audited = tuple(Candidate(
        c.action, c.rejection, c.goal_ancestry, c.reachable_dependents,
        projections[c.action.id][1] - c.action.calls if c.action.id in projections else None,
        tuple(sorted((projections[c.action.id][0] - verified) & goals)) if c.action.id in projections else (),
    ) for c in candidates)
    return Choice(selected, audited, sequence, tuple(sorted(verified & goals)),
                  tuple(sorted((facts - verified) & goals)),
                  tuple(f"{key}: primary postconditions assumed, outcome not verified" for key in sequence),
                  goals <= facts, reason, explored)
