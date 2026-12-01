"""Stable issue codes and structured paths for rejected plans."""

from dataclasses import dataclass

from pydantic import ValidationError

Location = tuple[str | int, ...]


@dataclass(frozen=True, slots=True)
class PlanIssue:
    code: str
    location: Location
    message: str


class PlanValidationError(ValueError):
    def __init__(self, *issues: PlanIssue) -> None:
        self.issues = issues
        super().__init__("; ".join(
            f"{issue.code} at {issue.location}: {issue.message}" for issue in issues
        ))

    @classmethod
    def from_schema(
        cls, error: ValidationError, *, prefix: Location = (), code: str | None = None
    ) -> "PlanValidationError":
        return cls(*(
            PlanIssue(
                code or issue["type"],
                prefix + tuple(issue["loc"]) + tuple(issue.get("ctx", {}).get("path", ())),
                issue["msg"],
            )
            for issue in error.errors(include_input=False, include_url=False)
        ))
