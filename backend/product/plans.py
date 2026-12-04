"""Restricted offline goal routing and a typed, dependency-aware plan."""

from collections.abc import Callable
from dataclasses import dataclass
import json
import re

from backend.llm.planning_model import PlannerModel, PlannerPrompt, ProviderError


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


def model_plan(goal: str, propose: Callable[[str, tuple[str, ...]], str]) -> tuple[Step, ...]:
    """A model can propose a catalog route. The application's scope stays authoritative."""
    approved = plan(goal)
    catalog = tuple(step.app for step in approved)
    raw = propose(goal, catalog)
    if not isinstance(raw, str) or len(raw) > 2048:
        raise ValueError("Invalid planner response.")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or set(payload) != {"applications"}:
        raise ValueError("Planner must return only the applications field.")
    names = payload["applications"]
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        raise ValueError("Invalid planner application list.")
    if len(names) != len(catalog) or set(names) != set(catalog):
        raise ValueError("Planner changed the requested application scope.")
    return approved


def catalog_proposer(model: PlannerModel) -> Callable[[str, tuple[str, ...]], str]:
    """Bind a model without exposing tools, provider data or credentials to its prompt."""
    def propose(goal: str, catalog: tuple[str, ...]) -> str:
        prompt = PlannerPrompt(
            system="Return JSON with one applications array containing the requested catalog entries.",
            user=json.dumps({"goal": goal, "catalog": catalog}),
            attempt=1,
        )
        try:
            return model.generate(prompt, timeout=10).content
        except ProviderError as exc:
            raise ValueError(f"Planner provider failed ({exc.code.value}).") from exc
    return propose
