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


@dataclass(frozen=True)
class Budget:
    calls: int
    decisions: int


@dataclass(frozen=True)
class Candidate:
    action: Action
    rejection: tuple[str, ...]
    downstream: tuple[str, ...]
    estimated_downstream_calls: int | None


@dataclass(frozen=True)
class Choice:
    selected: Action | None
    candidates: tuple[Candidate, ...]
    sequence: tuple[str, ...]
    predicted_goals: tuple[str, ...]
    reason: str
    explored_states: int


def choose(
    actions: tuple[Action, ...], verified: frozenset[str], goals: frozenset[str],
    budget: Budget, selector: Selector, guard: Callable[[Action], tuple[str, ...]], *,
    blocked: frozenset[str] = frozenset(), depth: int = 4, width: int = 16,
) -> Choice:
    if (not 1 <= depth <= 8 or not 1 <= width <= 64 or len(actions) > 128
            or len({a.id for a in actions}) != len(actions) or any(a.calls <= 0 for a in actions)):
        raise ValueError("invalid bounded search inputs")
    if selector not in {"fixed", "greedy", "goal"}:
        raise ValueError("unknown recovery selector")
    guards = {a.id: guard(a) for a in actions}
    ancestors = goals - verified
    while True:
        expanded = ancestors | frozenset(
            fact for a in actions if a.produces & ancestors and not guards[a.id] for fact in a.requires
        )
        if expanded == ancestors:
            break
        ancestors = expanded

    candidates = []
    for a in actions:
        reasons = list(guards[a.id])
        if a.id in blocked:
            reasons.append("already_attempted")
        if not a.requires <= verified:
            reasons.append("unverified_dependencies")
        if a.calls > budget.calls or budget.decisions < 1:
            reasons.append("budget")
        if a.produces <= verified:
            reasons.append("no_new_verified_fact")
        if not a.produces & ancestors:
            reasons.append("outside_goal_ancestry")
        impact = a.produces & ancestors
        candidates.append(Candidate(a, tuple(reasons), tuple(sorted(impact)), None))

    feasible = [c.action for c in candidates if not c.rejection]
    if not feasible:
        return Choice(None, tuple(candidates), (), tuple(sorted(verified & goals)), "no_safe_progress", 0)
    # Search each feasible first action with the same bound. Projected facts are
    # hypotheses only. The caller rechecks observations and executes one action.
    def rank(node):
        facts, spent, sequence, _ = node
        return (-len(goals & facts), -len(ancestors & facts), spent, len(sequence), sequence)

    projections = {}
    explored = 0
    for first in feasible:
        groups = frozenset({first.group}) if first.group else frozenset()
        best = (verified | first.produces, first.calls, (first.id,), groups)
        frontier = [best]
        for _ in range(1, min(depth, budget.decisions)):
            possible = {}
            for facts, spent, sequence, used in frontier:
                for a in actions:
                    if (guards[a.id] or a.id in blocked or a.id in sequence or a.group and a.group in used
                            or not a.requires <= facts or a.produces <= facts or spent + a.calls > budget.calls):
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
    audited = tuple(Candidate(c.action, c.rejection, c.downstream,
                              projections[c.action.id][1] - c.action.calls if c.action.id in projections else None)
                    for c in candidates)
    return Choice(selected, audited, sequence, tuple(sorted(facts & goals)), reason, explored)
