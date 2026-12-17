"""Deterministic product artifact checks, independent of model assertions."""

from decimal import Decimal, InvalidOperation
from io import BytesIO
import re
import unicodedata

from .local_tools import TOOLS, csv_rows


_PLACEHOLDER = re.compile(
    r"(?:tbd|todo|placeholder|lorem ipsum.*|(?:insert|add) (?:text|content|details) here|"
    r"(?:csv )?rows for .+|(?:checklist|bullet|action) items(?: for .+)?|"
    r"(?:[\w -]+ )?(?:explainer|report|document|slide|presentation) content|"
    r"(?:handoff|report|project|schedule|task) details)(?:[.!])?",
    re.IGNORECASE,
)
_FILE = re.compile(r"(?<![\w.-])[\w][\w.-]*\.(?:txt|md|pdf|docx|pptx|xlsx)\b", re.IGNORECASE)
_FORMULA = re.compile(r"\b(?:include|use|add|calculate with|using|with)\s+(?:an?\s+)?(?:Excel\s+)?formulas?\b",
                      re.IGNORECASE)
_NUMERIC_HEADERS = {"rows", "present", "numeric", "minimum", "maximum", "sum", "count", "revenue"}
_QUOTED = re.compile(r'\binclude (?:the phrase|the exact text)\s+["“]([^"”\n]+)["”]', re.IGNORECASE)
_SECTION = re.compile(r'\b(?:section|heading) (?:named|titled|called)\s+["“]([^"”\n]+)["”]', re.IGNORECASE)


def _body(value: str) -> list[str]:
    return [body for line in value.splitlines()
            if (body := re.sub(r"^(?:#{1,6}\s+|[-*]\s+(?:\[[ xX]\]\s+)?)+", "", line.strip()))]


def check_draft(tool: str, value: str, *, authored: bool) -> None:
    if tool == "write-xlsx":
        headers, *rows = csv_rows(value)
        names = [header.strip().casefold() for header in headers]
        if not all(names) or len(set(names)) != len(names):
            raise ValueError("A workbook needs distinct nonempty column headers.")
        if not rows or not any(any(cell.strip() for cell in row) for row in rows):
            raise ValueError("A workbook needs data rows under its column headers.")
        if authored and any(_PLACEHOLDER.fullmatch(cell.strip()) for row in rows for cell in row):
            raise ValueError("Replace placeholder workbook cells with actual values.")
    if not authored:
        return
    lines = _body("\n".join(line for line in value.splitlines() if not re.match(r"^#{1,6}\s+", line.lstrip())))
    if not lines or any(_PLACEHOLDER.fullmatch(line) for line in lines):
        raise ValueError("Write the requested content itself and replace placeholder lines.")


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", " ".join(_body(value))).split())


def validate_synthesis(kind: str, value: str, sources: list[str]) -> None:
    if kind == "table":
        check_draft("write-xlsx", value, authored=True)
        if value.lstrip().startswith("```"):
            raise ValueError("Expected literal CSV without Markdown fences")
        return
    titles, bodies = [], []
    for line in filter(None, map(str.strip, value.splitlines())):
        if heading := re.fullmatch(r"#{1,6}\s+(.+)", line):
            titles.append(heading[1].casefold())
            bodies.append([])
        elif bodies:
            bodies[-1].append(line)
        else:
            raise ValueError("Start the draft with a section heading")
    if not titles or len(titles) != len(set(titles)) or any(not body for body in bodies):
        raise ValueError("Expected unique sections with content")
    for body in bodies:
        material = "\n".join(body)
        citations = re.findall(r"\[([0-9]+)\]", material)
        if not citations or any(not 1 <= int(reference) <= len(sources) for reference in citations):
            raise ValueError("Every section needs a valid source citation")
        check_draft("write-docx", re.sub(r"\[[0-9]+\]", "", material), authored=True)
        if kind == "word" and all(re.match(r"^(?:[-*]\s|\d+[.)]\s)", line) for line in body):
            raise ValueError("Each report section needs explanatory prose, not only outline items")
        if kind == "slides" and (len(body) > 5 or any(not line.startswith("- ") or len(line) > 120 for line in body)):
            raise ValueError("Each slide needs at most five concise bullets")


def _same_cell(header: str, observed: str, expected: str) -> bool:
    if observed == expected:
        return True
    if header.casefold() in _NUMERIC_HEADERS:
        try:
            return Decimal(observed) == Decimal(expected)
        except InvalidOperation:
            return False
    return False


def verify_document(tool: str, raw: bytes, observed: str, label: str, values: list[str]) -> bool:
    rendered = TOOLS[tool].render(label, values)
    check_draft(tool, rendered, authored=False)
    if tool == "write-xlsx":
        header, *expected = csv_rows(rendered)
        actual_header, *actual = csv_rows(observed)
        return (actual_header == header and len(actual) == len(expected)
                and all(_same_cell(key, got, want)
                        for row, target in zip(actual, expected, strict=True)
                        for key, got, want in zip(header, row, target, strict=True)))
    if tool == "write-docx":
        from docx import Document

        document = Document(BytesIO(raw))
        first, *body = document.paragraphs
        expected_headings = [(min(len(m[1]), 4), m[2]) for line in rendered.splitlines()
                             if (m := re.fullmatch(r"(#{1,6})\s+(.+)", line.strip()))]
        actual_headings = [(int(p.style.name[-1]), p.text) for p in body
                           if re.fullmatch(r"Heading [1-4]", p.style.name)]
        return (first.style.name == "Title" and first.text == label
                and actual_headings == expected_headings
                and _normalized("\n".join(p.text for p in body)) == _normalized(rendered))
    if tool == "write-pdf":
        return _normalized(observed) == _normalized(label + "\n" + rendered)
    if tool == "write-pptx":
        from pptx import Presentation

        slides = Presentation(BytesIO(raw)).slides
        bodies = [next((item for item in slide.placeholders if item.placeholder_format.idx == 1), None)
                  for slide in slides]
        if not slides or any(slide.shapes.title is None or not slide.shapes.title.text.strip() or
                             body is None or not body.text.strip() for slide, body in zip(slides, bodies, strict=True)):
            return False
        titles = {slide.shapes.title.text for slide in slides}
        expected_titles = set()
        section = None
        for line in filter(None, map(str.strip, rendered.splitlines())):
            if heading := re.match(r"^#{1,6}\s+(.+)", line):
                section = heading[1][:100]
            elif section is not None:
                expected_titles.add(section)
        if not expected_titles <= titles or not titles <= expected_titles | {label[:100]}:
            return False
        slide_body = "\n".join(body.text for body in bodies)
        # Section headings can be promoted to titles or repeated across slides.
        expected = "\n".join(line for line in rendered.splitlines() if not re.match(r"^#{1,6}\s+", line.lstrip()))
        return _normalized(slide_body) == _normalized(expected)
    return observed == rendered


def objective_plan_issues(goal: str, filenames: set[str], sources: set[str]) -> list[str]:
    # These are checkable user requirements. Broader semantics still need review.
    names = {match.group() for match in _FILE.finditer(goal)
             if re.search(r"\b(?:as|into|named|write|create|author|produce|save)(?:\s+(?:a|the))?\s+$",
                          goal[max(0, match.start() - 30):match.start()], re.I)}
    names -= sources
    issues = (["Keep the explicitly requested local filenames."] if names - filenames else [])
    if _FORMULA.search(goal) and not re.search(r"\b(?:no|without)\s+(?:Excel\s+)?formulas?\b", goal, re.I):
        issues.append("The safe workbook writer produces literal values. Formula generation needs a supported contract.")
    return issues


def requires_one_page(goal: str) -> bool:
    return bool(re.search(r"\b(?:one[- ]page|single[- ]page|1[- ]page)\s+(?:PDF|\.pdf)\b", goal, re.I))


def required_text(goal: str) -> tuple[list[str], list[str]]:
    return _QUOTED.findall(goal), _SECTION.findall(goal)
