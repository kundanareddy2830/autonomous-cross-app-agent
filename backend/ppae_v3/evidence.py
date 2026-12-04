"""Bindings supplied by the trusted simulator catalog, outside selector control."""

from dataclasses import dataclass

from .planner import Outcome


@dataclass(frozen=True)
class Claim:
    fact: str
    target: str
    fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class Contract:
    source: str
    target: str
    claims: tuple[Claim, ...]
    intent: tuple[str, str, str] | None = None
    post_mutation_calls: int = 1

    def __post_init__(self) -> None:
        if self.post_mutation_calls < 1:
            raise ValueError("mutation verification needs a positive call reserve")
        if len({claim.fact for claim in self.claims}) != len(self.claims):
            raise ValueError("postconditions must have unique identities")


@dataclass(frozen=True)
class Finding:
    outcome: Outcome
    claims: tuple[Claim, ...] = ()
    revision: int | None = None
    intent: tuple[str, str, str] | None = None
