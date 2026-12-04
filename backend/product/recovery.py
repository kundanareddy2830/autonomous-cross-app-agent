"""Small evidence and invalidation policies for matched product experiments."""

from dataclasses import dataclass
from typing import Literal

from .provider import Fields, LOCAL_ACCOUNT, Observation

Attribution = Literal["operation", "acknowledgment", "calendar-identity", "hypotheses"]


def content_matches(observed: Observation | None, *, account_id: str,
                    target: str, expected: Fields) -> bool:
    """Current content evidence does not attribute a historical write."""
    return (observed is not None and observed.account_id == account_id and observed.fresh
            and observed.target == target and observed.fields == expected)


@dataclass(frozen=True)
class RecoveryPolicy:
    attribution: Attribution = "operation"
    field_scoped: bool = True

    def confirms(self, observed: Observation | None, *, target: str, operation: str,
                 expected: Fields, acknowledged: bool, account_id: str = LOCAL_ACCOUNT) -> bool:
        if observed is None or not content_matches(observed, account_id=account_id,
                                                   target=target, expected=expected):
            return False
        if observed.operation is not None and not observed.marker_eligible:
            return False
        if self.attribution == "hypotheses":
            # Adapted set-based adjudication. Matching content by itself is
            # compatible with both the intended write and an external writer.
            possible_writers = {operation, None} if observed.operation is None else {observed.operation}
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
