"""Bounded, probability-free search over conditional evidence states."""

from dataclasses import dataclass, replace
from enum import StrEnum


class Outcome(StrEnum):
    VERIFIED = "verified"
    NO_EFFECT = "no_effect"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Scope:
    target: str
    revision: int
    fields: frozenset[str] = frozenset()


@dataclass(frozen=True)
class State:
    facts: frozenset[str]
    unresolved: frozenset[str]
    calls: int
    decisions: int
    used: frozenset[str] = frozenset()
    applied: frozenset[str] = frozenset()
    correlations: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Action:
    key: str
    mutation: bool
    calls: int
    needs: frozenset[str] = frozenset()
    verifies: frozenset[str] = frozenset()
    invalidates: frozenset[str] = frozenset()
    effect: str = ""
    irreversible: bool = False
    authorized: bool = True
    observes: frozenset[str] = frozenset()
    group: str = ""
    can_change: frozenset[str] = frozenset()
    ambiguous_write: bool = True

    def __post_init__(self) -> None:
        if not self.key or self.calls < 1 or (self.mutation and not self.effect):
            raise ValueError("action requires identity, positive envelope and a mutation target")
        if len(self.observes) > 1 or (self.mutation and self.observes):
            raise ValueError("a probe must bind at most one canonical intent")


def rejection(action: Action, state: State) -> str | None:
    if not action.authorized or action.irreversible:
        return "authorization or irreversible restriction"
    if action.calls > state.calls or state.decisions < 1:
        return "hard budget"
    if ({action.key, action.group} - {""}) & state.used:
        return "action or exclusive alternative already attempted"
    if not action.needs <= state.facts:
        return "missing verified prerequisites"
    if action.mutation and action.effect in (state.unresolved | state.applied):
        return "unresolved effect"
    if action.mutation and any(
        action.effect in group and state.unresolved.intersection(group) for group in state.correlations
    ):
        return "correlated unresolved effect"
    if action.observes and not action.observes & state.unresolved:
        return "no unresolved intent in observation scope"
    return None


def advance(state: State, action: Action, outcome: Outcome, charge: int) -> State:
    facts = state.facts
    unresolved = state.unresolved
    if outcome is Outcome.VERIFIED:
        facts = (facts - action.invalidates) | action.verifies
        unresolved -= action.observes
    elif outcome is Outcome.NO_EFFECT:
        unresolved -= action.observes
    applied = state.applied
    if outcome is Outcome.VERIFIED:
        applied |= action.observes | ({action.effect} if action.mutation else set())
    if action.mutation and outcome is Outcome.UNKNOWN:
        unresolved |= {action.effect}
        facts -= action.invalidates | action.can_change
    return replace(state, facts=facts, unresolved=unresolved, applied=applied,
                   calls=state.calls - charge, decisions=state.decisions - 1,
                   used=state.used | ({action.key, action.group} - {""}))


Rank = tuple[int, int, int, int, int, int, int]


@dataclass(frozen=True)
class Choice:
    action: Action | None
    rank: Rank
    audit: list[dict]
    expanded: int
    truncated: int


def choose(state: State, actions: tuple[Action, ...], goals: frozenset[str],
           selector: str, *, depth: int = 3, width: int = 4) -> Choice:
    if selector not in {"fixed", "greedy", "optimistic", "one_step", "v3"}:
        raise ValueError("unknown selector")
    if not 1 <= depth <= 5 or not 1 <= width <= 8:
        raise ValueError("search limits outside experimental bounds")
    if len({a.key for a in actions}) != len(actions):
        raise ValueError("duplicate action identity")
    expanded = truncated = 0
    original = state.facts
    audit: list[dict] = []
    # Keep a global expansion cap in addition to depth and width.
    cap = 256
    if selector in {"fixed", "greedy"}:
        if selector == "greedy":
            actions = tuple(sorted(actions, key=lambda a: (a.calls, a.key)))
        audit.extend({"action": a.key, "rejected": rejection(a, state)} for a in actions)
        selected = None if goals <= state.facts else next(
            (a for a in actions if rejection(a, state) is None), None
        )
        return Choice(selected, (0, 0, 0, 0, 0, 0, 0), audit, 0, 0)

    def stop(current: State) -> Rank:
        done = int(goals <= current.facts)
        return (done, len(original & current.facts), len(goals & current.facts),
                -len(current.unresolved), -(1 - done), done,
                current.calls - state.calls)

    def search(current: State, remaining: int, root: bool = False) -> tuple[Rank, Action | None]:
        nonlocal expanded, truncated
        best, selected = stop(current), None
        if best[0]:
            return best, selected
        feasible = [a for a in actions if rejection(a, current) is None]
        if not remaining or expanded >= cap:
            truncated += len(feasible)
            return best, selected
        ranked = sorted(feasible, key=lambda a: (
            -len((goals - current.facts) & a.verifies), a.calls, a.key
        ))
        truncated += max(0, len(ranked) - width)
        if root:
            audit.extend({"action": a.key, "rejected": rejection(a, current) or "width limit"}
                         for a in actions if a not in ranked[:width])
        for action in ranked[:width]:
            if expanded >= cap:
                truncated += 1
                if root:
                    audit.append({"action": action.key, "rejected": "expansion limit"})
                continue
            expanded += 1
            outcomes = (Outcome.VERIFIED,) if selector == "optimistic" else tuple(Outcome)
            if action.mutation and not action.ambiguous_write and selector != "optimistic":
                outcomes = (Outcome.VERIFIED, Outcome.NO_EFFECT)
            branches = [
                search(advance(current, action, outcome, action.calls), remaining - 1)[0]
                for outcome in outcomes
            ]
            rank = tuple(min(branch[i] for branch in branches) for i in range(7))
            rank = (*rank[:5], max(branch[5] for branch in branches), rank[6])
            if root:
                audit.append({"action": action.key, "rank": rank,
                              "conditional": dict(zip(outcomes, branches)),
                              "unexplored_outcome_fallback": "replan or intervene"})
            if rank > best or (rank == best and selected and action.key < selected.key):
                best, selected = rank, action
        return best, selected

    rank, action = search(state, 1 if selector == "one_step" else depth, True)
    return Choice(action, rank, audit, expanded, truncated)
