"""Bounded verification-read scheduling. Coverage describes capabilities, never evidence."""

from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class Read:
    id: str
    covers: frozenset[str]


@dataclass(frozen=True)
class Decision:
    first: str | None
    bundle: tuple[str, ...]
    expansions: int
    truncated: bool


def choose(reads: tuple[Read, ...], certified: frozenset[str], goals: tuple[frozenset[str], ...],
           available: int, *, depth: int, limit: int = 256) -> Decision:
    """Use identical objective, ordering and expansion cap for both lookahead depths."""
    if depth not in (2, 3) or limit < 1:
        raise ValueError("Invalid search bounds")
    if len({read.id for read in reads}) != len(reads):
        raise ValueError("Duplicate read identity")
    required = frozenset().union(*goals)
    missing = required - certified
    if not missing or available <= 0:
        return Decision(None, (), 0, False)
    useful = sorted((read for read in reads if read.covers & missing), key=lambda read: read.id)
    best: tuple[int, int, int, int] = (0, 0, 0, 0)
    selected: tuple[Read, ...] = ()
    expanded = 0
    truncated = False
    for size in range(1, min(depth, available, len(useful)) + 1):
        for bundle in combinations(useful, size):
            if expanded == limit:
                truncated = True
                break
            expanded += 1
            projected = certified.union(*(read.covers for read in bundle))
            completed = sum(goal <= projected for goal in goals)
            rank = (int(completed == len(goals)), completed, len(projected & missing), -size)
            if rank > best:
                best, selected = rank, bundle
        if truncated:
            break
    # Take the most useful member first, and replan from actual observations.
    first = min(selected, key=lambda read: (-len(read.covers & missing), read.id)).id if selected else None
    return Decision(first, tuple(read.id for read in selected), expanded, truncated)
