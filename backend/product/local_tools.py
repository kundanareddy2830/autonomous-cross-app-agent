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
    try:
        rows = list(csv.reader(StringIO(value), strict=True))
    except csv.Error:
        raise ValueError("Expected well-formed rectangular CSV") from None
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


def _checklist_rows(values: list[str]) -> list[str]:
    lines = [line.strip() for value in values for line in value.splitlines() if line.strip()]
    items = [line for line in lines if not re.match(r"^#{1,6}(?:\s|$)", line)]
    if not items:
        raise ValueError("Checklist requires at least one non-heading line")
    return items[:24]


def checklist(values: list[str]) -> str:
    items = []
    for line in _checklist_rows(values):
        body = re.sub(r"^[-*+]\s+", "", line)
        if not re.fullmatch(r"\[[ xX]\]\s+.+", body):
            body = "[ ] " + body
        items.append("- " + body)
    return "\n".join(items)


def outline(values: list[str]) -> str:
    return "\n\n".join(f"## Slide {i}\n\n- {line}"
                       for i, line in enumerate(extract(["\n".join(values)]).splitlines()[:12], 1))


def content_valid(tool: str, result: str, values: list[str]) -> bool:
    """Check specific output properties after independent filesystem read-back."""
    if tool in CONNECTED_READS:
        _, fields = CONNECTED_READS[tool]
        return csv_rows(result) == [list(fields), [spreadsheet_cell(value) for value in values]]
    if tool == "export-csv":
        expected = [[spreadsheet_cell(value) for value in row] for row in csv_rows(values[0])]
        return csv_rows(result) == expected
    if tool == "write-checklist":
        items = result.splitlines()[2:]
        try:
            # Existing digest-bound receipts can have the original prefixed rows.
            return items == checklist(values).splitlines() or items == ["- [ ] " + item for item in _checklist_rows(values)]
        except ValueError:
            return False
    return True


@dataclass(frozen=True)
class LocalTool:
    description: str
    suffix: str
    input_limit: int
    transform: Callable[[list[str]], str] | None

    def render(self, title: str, values: list[str]) -> str:
        if not 1 <= len(values) <= self.input_limit or sum(map(len, values)) > FIELDS_LIMIT * 2:
            raise ValueError("Tool inputs exceed the operation limit")
        if self.transform is None:
            raise ValueError("External operation requires the connected adapter")
        result = self.transform(values)
        if self.suffix == ".md":
            result = f"# {title}\n\n{result}\n"
        if not result.strip() or len(result) > FIELDS_LIMIT:
            raise ValueError("Empty or oversized tool output")
        return result


TOOLS = {
    "managed-file": LocalTool("Inspect or manage local files and create Word documents inside the managed workspace, outside Google Drive.", ".txt", 2, None),
    "windows-application": LocalTool("Use one approved JSON action on an isolated allowlisted Windows application.", ".txt", 1, None),
    "search-web": LocalTool("Search the public web with one approved query. Result includes source URLs.", ".txt", 1, None),
    "extract-website": LocalTool("Extract public text from one approved HTTPS URL.", ".txt", 1, None),
    "browser-workflow": LocalTool("Run a reviewed browser JSON recipe in an isolated context and record observations.", ".txt", 1, None),
    "browser-download": LocalTool("Run a reviewed browser JSON recipe ending in one bounded download.", ".bin", 1, None),
    "windows-notepad": LocalTool("Perform one scoped Notepad action from a reviewed JSON recipe.", ".txt", 1, None),
    "windows-screenshot": LocalTool("Capture only the workspace Notepad window from a reviewed recipe.", ".png", 1, None),
    "ai-synthesize": LocalTool("Draft a grounded analysis from approved source text using the hosted model.", ".md", 4, None),
    "write-txt": LocalTool("Write verified text to a plain text file.", ".txt", 4, "\n\n".join),
    "write-docx": LocalTool("Write a Word document from verified text.", ".docx", 4, "\n\n".join),
    "write-pdf": LocalTool("Write an ASCII text PDF.", ".pdf", 4, "\n\n".join),
    "write-xlsx": LocalTool("Write a literal-cell workbook from one CSV.", ".xlsx", 1, table),
    "write-pptx": LocalTool("Write briefing slides from verified text.", ".pptx", 4, "\n\n".join),
    "write-google-sheet": LocalTool("Write reserved row: period string and integer revenue, in order.", ".remote", 2, None),
    "write-selected-sheet": LocalTool("Write an attached Sheet reservation using ordered inputs: destination field, text label, integer value.", ".remote", 3, None),
    "insert-google-event": LocalTool("Insert one event in the reserved window with one short summary input.", ".remote", 1, None),
    "create-calendar-event": LocalTool("Create an event with three ordered text inputs: title, ISO start and ISO end with offsets.", ".remote", 3, None),
    "upload-drive-text": LocalTool("Create a Drive text file with two ordered inputs: .txt filename and file contents.", ".remote", 2, None),
    "upload-drive-binary": LocalTool("Upload an approved local PDF, DOCX, XLSX or PPTX using its binary field.", ".remote", 1, None),
    "create-gmail-draft": LocalTool("Create an unsent email draft using three ordered inputs: recipient, subject and body.", ".remote", 3, None),
    "send-gmail-draft": LocalTool("Send an existing draft after explicit review of four ordered inputs: draft identity, recipient, subject and body.", ".remote", 4, None),
    "extract-text": LocalTool("Extract the first 24 nonempty lines of a text input.", ".md", 1, extract),
    "profile-csv": LocalTool("Profile numeric values and missing data by CSV column.", ".csv", 1, profile),
    "export-csv": LocalTool("Normalize CSV as a spreadsheet-compatible deliverable.", ".csv", 1, table),
    "write-report": LocalTool("Assemble up to four input texts as Markdown sections.", ".md", 4, report),
    "write-checklist": LocalTool("Convert up to four texts into reviewable Markdown checklist items.", ".md", 4, checklist),
    "write-outline": LocalTool("Convert up to four texts into a Markdown slide outline.", ".md", 4, outline),
}

# Each read node exports the reviewed resource's ordered fields as one CSV row
# that the same graph can profile, normalize, or include in a document.
CONNECTED_READS = {
    "read-google-drive": ("google-drive", ("period", "revenue")),
    "read-google-sheet": ("google-sheet", ("period", "revenue")),
    "read-google-calendar": ("google-calendar", ("summary", "start", "end")),
}


def snapshot_tool(source: str, fields: tuple[str, ...]) -> LocalTool:
    references = ", ".join(f"input:{source}.{field}" for field in fields)

    def snapshot(values: list[str]) -> str:
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(fields)
        writer.writerow(map(spreadsheet_cell, values))
        return output.getvalue()

    return LocalTool(f"Read the configured resource into a local CSV. Required inputs in order: {references}",
                     ".csv", len(fields), snapshot)


TOOLS.update({tool: snapshot_tool(source, fields) for tool, (source, fields) in CONNECTED_READS.items()})
