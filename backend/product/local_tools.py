"""Bounded, deterministic transformations for the restricted local workspace."""

from collections.abc import Callable
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import StringIO
import json
import re

FIELDS_LIMIT = 16_000


def extract(values: list[str]) -> str:
    lines = [line.strip() for line in values[0].splitlines() if line.strip()]
    return "\n".join(lines[:24])


def csv_rows(value: str) -> list[list[str]]:
    rows = list(csv.reader(StringIO(value), strict=True))
    if (not rows or not rows[0] or len(rows[0]) > 40 or len(rows) > 501
            or any(len(row) != len(rows[0]) for row in rows)):
        raise ValueError("Expected a rectangular CSV with at most 500 data rows and 40 columns")
    return rows


def profile(values: list[str]) -> str:
    header, *rows = csv_rows(values[0])
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("column", "rows", "present", "numeric", "minimum", "maximum", "sum"))
    for index, column in enumerate(header):
        present = [row[index] for row in rows if row[index].strip()]
        numeric = []
        for value in present:
            if re.fullmatch(r"[+-]?[0-9]{1,14}(?:\.[0-9]{1,8})?", value.strip()):
                try:
                    numeric.append(Decimal(value))
                except InvalidOperation:
                    pass
        writer.writerow((spreadsheet_cell(column), len(rows), len(present), len(numeric),
                         min(numeric, default=""), max(numeric, default=""), sum(numeric) if numeric else ""))
    return output.getvalue()


def spreadsheet_cell(value: str) -> str:
    stripped = value.lstrip()
    dangerous = stripped.startswith(("=", "+", "-", "@")) and not re.fullmatch(
        r"[+-]?[0-9]{1,20}(?:\.[0-9]{1,12})?", stripped)
    return "'" + value if dangerous or value.startswith(("\t", "\r", "\n")) else value


def table(values: list[str]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    for row in csv_rows(values[0]):
        writer.writerow(map(spreadsheet_cell, row))
    return output.getvalue()


def report(values: list[str]) -> str:
    return "\n\n".join(f"## Section {i}\n\n{value.strip()}" for i, value in enumerate(values, 1))


def checklist(values: list[str]) -> str:
    return "\n".join(f"- [ ] {line}" for line in extract(["\n".join(values)]).splitlines())


def outline(values: list[str]) -> str:
    return "\n\n".join(f"## Slide {i}\n\n- {line}"
                       for i, line in enumerate(extract(["\n".join(values)]).splitlines()[:12], 1))


@dataclass(frozen=True)
class LocalTool:
    description: str
    suffix: str
    input_limit: int
    transform: Callable[[list[str]], str]

    def render(self, title: str, values: list[str]) -> str:
        if not 1 <= len(values) <= self.input_limit or sum(map(len, values)) > FIELDS_LIMIT * 2:
            raise ValueError("Tool inputs exceed the operation limit")
        result = self.transform(values)
        if self.suffix == ".md":
            result = f"# {title}\n\n{result}\n"
        if not result.strip() or len(result) > FIELDS_LIMIT:
            raise ValueError("Empty or oversized tool output")
        return result


TOOLS = {
    "extract-text": LocalTool("Extract the first 24 nonempty lines of a text input.", ".md", 1, extract),
    "profile-csv": LocalTool("Profile numeric values and missing data by CSV column.", ".csv", 1, profile),
    "export-csv": LocalTool("Normalize CSV as a spreadsheet-compatible deliverable.", ".csv", 1, table),
    "write-report": LocalTool("Assemble up to four input texts as Markdown sections.", ".md", 4, report),
    "write-checklist": LocalTool("Convert up to four texts into reviewable Markdown checklist items.", ".md", 4, checklist),
    "write-outline": LocalTool("Convert up to four texts into a Markdown slide outline.", ".md", 4, outline),
}
