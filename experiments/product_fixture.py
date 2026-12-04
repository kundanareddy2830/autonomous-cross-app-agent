"""Strict reviewer fixture schema. Criteria stay outside executor plans."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
Scalar = int | Annotated[str, StringConstraints(max_length=500)]
App = Literal["calendar", "sheets", "gmail-draft"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Task(Record):
    id: Key
    app: App
    scopes: dict[Key, list[Key]]
    needs: list[Key] = Field(default_factory=list, max_length=8)


class Criterion(Record):
    # These independent expectations may intentionally disagree with the plan.
    fields: dict[Key, Scalar]
    requires: list[Key] = Field(default_factory=list, max_length=8)


class Change(Record):
    source: Key
    values: dict[Key, Scalar]


class Fault(Record):
    task: Key
    phase: Literal["before", "after"]
    evidence: Literal["normal", "missing-marker", "wrong-marker", "stale"] = "normal"


class Fixture(Record):
    name: Key
    family: Key
    goal: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    budget: int = Field(ge=5, le=40)
    sources: dict[Key, dict[Key, Scalar]] = Field(min_length=1, max_length=6)
    tasks: list[Task] = Field(min_length=1, max_length=8)
    permits: list[App] = Field(min_length=1, max_length=3)
    criteria: dict[Key, Criterion]
    goal_tasks: list[Key] = Field(min_length=1, max_length=8)
    faults: list[Fault] = Field(default_factory=list, max_length=3)
    edits: list[Change] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def consistent(self) -> "Fixture":
        seen = set()
        for task in self.tasks:
            if (task.id in seen or task.app not in self.permits or not task.scopes
                    or len(set(task.needs)) != len(task.needs) or not set(task.needs) <= seen):
                raise ValueError("duplicate, unauthorized or non-topological task")
            projected = set()
            for source, fields in task.scopes.items():
                if (source not in self.sources or not fields or len(fields) != len(set(fields))
                        or not set(fields) <= self.sources[source].keys() or projected.intersection(fields)):
                    raise ValueError("invalid or ambiguous field binding")
                projected.update(fields)
            seen.add(task.id)
        if set(self.criteria) != seen or not set(self.goal_tasks) <= seen:
            raise ValueError("missing or unknown independent criteria")
        earlier = set()
        for task in self.tasks:
            criterion = self.criteria[task.id]
            if not criterion.fields or not set(criterion.requires) <= earlier:
                raise ValueError("invalid independent criterion dependency")
            earlier.add(task.id)
        if any(fault.task not in seen for fault in self.faults) or len({f.task for f in self.faults}) != len(self.faults):
            raise ValueError("invalid or duplicate fault target")
        if any(edit.source not in self.sources or not edit.values
               or not edit.values.keys() <= self.sources[edit.source].keys() for edit in self.edits):
            raise ValueError("invalid source edit")
        if len(set(self.permits)) != len(self.permits) or len(set(self.goal_tasks)) != len(self.goal_tasks):
            raise ValueError("duplicate permit or goal task")
        return self
