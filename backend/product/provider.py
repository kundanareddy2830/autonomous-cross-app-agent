"""Provider capabilities available to the product executor."""

from dataclasses import dataclass
from typing import Protocol


Fields = dict[str, str | int]


@dataclass(frozen=True)
class Observation:
    target: str
    revision: int
    fields: Fields
    operation: str | None = None


class Provider(Protocol):
    mode: str

    def read(self, target: str) -> Observation | None: ...
    def create(self, target: str, operation: str, fields: Fields) -> None: ...
