"""Provider capabilities available to the product executor."""

from dataclasses import dataclass
from typing import Protocol


LOCAL_ACCOUNT = "local-simulator"

Fields = dict[str, str | int]


@dataclass(frozen=True)
class Observation:
    target: str
    revision: int
    fields: Fields
    operation: str | None = None
    account_id: str = LOCAL_ACCOUNT
    fresh: bool = True
    marker_eligible: bool = True


class Provider(Protocol):
    mode: str
    account_id: str

    def read(self, target: str) -> Observation | None: ...
    def create(self, target: str, operation: str, fields: Fields) -> None: ...
