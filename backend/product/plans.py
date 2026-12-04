"""Restricted offline goal routing and a typed, dependency-aware plan."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Step:
    app: str
    fields: tuple[str, ...]
    needs: tuple[str, ...] = ()


def plan(goal: str) -> tuple[Step, ...]:
    """Offline catalog routing. External context and provider grants come from the app."""
    if not 3 <= len(goal.strip()) <= 500:
        raise ValueError("Enter an objective of 3 to 500 characters.")
    words = set(re.findall(r"[a-z]+", goal.lower()))
    if words & {"send", "delete", "share", "invite", "overwrite"}:
        raise ValueError("This catalog supports new Sheets, Calendar, and Gmail draft artifacts only.")
    sheets = bool(words & {"sheets", "spreadsheet", "workbook"})
    calendar = bool(words & {"calendar", "schedule"})
    draft = "draft" in words
    if not any((sheets, calendar, draft)):
        raise ValueError("Specify a spreadsheet, calendar event, or email draft for the sample quarterly report.")
    steps = []
    if sheets:
        steps.append(Step("sheets", ("period", "revenue")))
    if calendar:
        steps.append(Step("calendar", ("period",)))
    if draft:
        steps.append(Step("gmail-draft", ("period", "revenue"),
                          tuple(step.app for step in steps)))
    return tuple(steps)
