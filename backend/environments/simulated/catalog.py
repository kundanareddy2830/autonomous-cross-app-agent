"""Typed arguments and trusted capabilities for the simulated applications."""

from dataclasses import dataclass
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from backend.state.schemas import RiskClassification as Risk, ReversibilityClassification as Reversibility, Schema
from backend.tools.registry import ToolRegistry, ToolSpec

Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(max_length=32768)]
Revision = Annotated[int, Field(strict=True, gt=0)]
ReferenceIds = Annotated[tuple[Key, ...], Field(max_length=32)]
Cell = str | int | float | bool | None
Rows = Annotated[list[Annotated[dict[Title, Cell], Field(max_length=32)]], Field(max_length=250)]
Attendees = Annotated[tuple[Title, ...], Field(max_length=32)]
FilePath = Annotated[str, StringConstraints(min_length=1, max_length=240)]


class SearchArgs(Schema):
    query: Annotated[str, StringConstraints(max_length=200)] = ""


class ObjectArgs(Schema):
    object_id: Key


class RevisionArgs(ObjectArgs):
    expected_version: Revision


class CreateArgs(Schema):
    creation_key: Key
    title: Title
    source_ids: ReferenceIds = ()


class DriveCreateArgs(CreateArgs):
    text: Text


class DriveUpdateArgs(RevisionArgs):
    title: Title | None = None
    text: Text | None = None

    @model_validator(mode="after")
    def check_changes(self) -> Self:
        if self.title is None and self.text is None:
            raise ValueError("at least one document field must be updated")
        return self


class SheetsCreateArgs(CreateArgs):
    rows: Rows


class SheetsUpdateArgs(RevisionArgs):
    rows: Rows


class CalendarCreateArgs(CreateArgs):
    start_at: AwareDatetime
    attendees: Attendees = ()


class CalendarUpdateArgs(RevisionArgs):
    title: Title | None = None
    start_at: AwareDatetime | None = None
    attendees: Attendees | None = None

    @model_validator(mode="after")
    def check_changes(self) -> Self:
        if self.title is None and self.start_at is None and self.attendees is None:
            raise ValueError("at least one event field must be updated")
        return self


class GmailDraftArgs(CreateArgs):
    recipients: Annotated[tuple[Title, ...], Field(min_length=1, max_length=32)]
    body: Text


class FileReadArgs(Schema):
    path: FilePath


class FileWriteArgs(FileReadArgs):
    text: Text


class FileListArgs(Schema):
    directory: FilePath = "."


class SummaryArgs(Schema):
    report_id: Key


@dataclass(frozen=True, slots=True)
class AdapterSpec:
    tool: ToolSpec
    app: str
    action: str
    kind: str = ""


def _spec(
    app: str, action: str, args: type[Schema], *, kind: str = "",
    risk: Risk = Risk.READ_ONLY, reversibility: Reversibility = Reversibility.NOT_APPLICABLE,
) -> AdapterSpec:
    mode = "read" if risk is Risk.READ_ONLY else "write"
    return AdapterSpec(
        ToolSpec(
            f"{app}.{action}", args, risk, reversibility, frozenset({f"sim.{app}.{mode}"}),
            description=f"{action.capitalize()} in the simulated {app} application.",
            artifact_arguments=frozenset({"object_id", "report_id", "source_ids"} & args.model_fields.keys()),
        ),
        app, action, kind,
    )


def _write(app: str, action: str, args: type[Schema], kind: str, reversible: bool = True) -> AdapterSpec:
    return _spec(
        app, action, args, kind=kind, risk=Risk.EXTERNAL_EFFECT,
        reversibility=Reversibility.REVERSIBLE if reversible else Reversibility.IRREVERSIBLE,
    )


_specs = (
    _spec("drive", "search", SearchArgs),
    _spec("drive", "read", ObjectArgs),
    _write("drive", "create", DriveCreateArgs, "document"),
    _write("drive", "update", DriveUpdateArgs, "document"),
    _write("drive", "delete", RevisionArgs, "document", reversible=False),
    _spec("sheets", "read", ObjectArgs),
    _write("sheets", "create", SheetsCreateArgs, "spreadsheet"),
    _write("sheets", "update", SheetsUpdateArgs, "spreadsheet"),
    _spec("calendar", "read", ObjectArgs),
    _write("calendar", "create", CalendarCreateArgs, "event"),
    _write("calendar", "update", CalendarUpdateArgs, "event"),
    _write("calendar", "cancel", RevisionArgs, "event", reversible=False),
    _spec("gmail", "search", SearchArgs),
    _spec("gmail", "read", ObjectArgs),
    _write("gmail", "draft", GmailDraftArgs, "message"),
    _write("gmail", "send", ObjectArgs, "message", reversible=False),
    _spec("files", "read", FileReadArgs),
    _spec("files", "list", FileListArgs),
    _spec("files", "write", FileWriteArgs, risk=Risk.LOCAL_WRITE, reversibility=Reversibility.REVERSIBLE),
    _spec("python", "summarize", SummaryArgs, risk=Risk.LOCAL_WRITE, reversibility=Reversibility.REVERSIBLE),
    _spec("python", "read", ObjectArgs),
)

CATALOG = {spec.tool.name: spec for spec in _specs}


def simulator_registry() -> ToolRegistry:
    return ToolRegistry((spec.tool for spec in CATALOG.values()), predicates=("exists", "is_current"))
