"""Small evidence and invalidation policies for matched product experiments."""

from dataclasses import dataclass
from typing import Literal

from .provider import Fields, Observation

Attribution = Literal["operation", "acknowledgment", "calendar-identity", "hypotheses"]


@dataclass(frozen=True)
class RecoveryPolicy:
    attribution: Attribution = "operation"
    field_scoped: bool = True

    def confirms(self, observed: Observation | None, *, target: str, operation: str,
                 expected: Fields, acknowledged: bool) -> bool:
        if observed is None or observed.target != target or observed.fields != expected:
            return False
        if self.attribution == "hypotheses":
            # Adapted set-based adjudication. Matching content by itself is
            # compatible with both the intended write and an external writer.
            possible_writers = {operation, "external"} if observed.operation is None else {observed.operation}
            if acknowledged:
                possible_writers &= {operation}
            return possible_writers == {operation}
        if acknowledged:
            return observed.operation is None or observed.operation == operation
        if self.attribution == "operation":
            return observed.operation == operation
        if self.attribution == "calendar-identity":
            # Adapted identity-based reference. Only the Calendar fixture exposes
            # an event ID fixed before dispatch and scoped to the owned calendar.
            return target.startswith("calendar:") and observed.operation in (None, operation)
        return False
