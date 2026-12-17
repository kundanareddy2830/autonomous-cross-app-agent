"""Bounded projections of user-allowlisted documents and native file writers."""

import csv
import re
from io import BytesIO, StringIO
from textwrap import wrap
from zipfile import ZipFile
from xml.sax.saxutils import escape

from .local_tools import FIELDS_LIMIT, csv_rows

FORMATS = {".docx", ".pdf", ".xlsx", ".pptx"}
FILE_LIMIT = 2_000_000


def extract_document(raw: bytes, suffix: str) -> str:
    if len(raw) > FILE_LIMIT:
        raise ValueError("Document exceeds 2 MB")
    source = BytesIO(raw)
    if suffix != ".pdf":
        with ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > 512 or sum(x.file_size for x in entries) > 8_000_000:
                raise ValueError("Expanded Office package exceeds limit")
            if any(x.filename.lower().endswith("vbaproject.bin") for x in entries):
                raise ValueError("Macro-enabled documents are unsupported")
        source.seek(0)
    if suffix == ".docx":
        from docx import Document
        doc = Document(source)
        lines = [p.text for p in doc.paragraphs]
        lines.extend("\t".join(c.text for c in row.cells) for table in doc.tables for row in table.rows)
    elif suffix == ".pdf":
        from pypdf import PdfReader
        doc = PdfReader(source, strict=True)
        if doc.is_encrypted or len(doc.pages) > 40:
            raise ValueError("Encrypted or oversized PDF")
        lines = [page.extract_text() for page in doc.pages]
    elif suffix == ".pptx":
        from pptx import Presentation
        slides = Presentation(source).slides
        if len(slides) > 60:
            raise ValueError("Too many slides")
        lines = [shape.text for slide in slides for shape in slide.shapes if shape.has_text_frame]
    elif suffix == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(source, read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.worksheets) != 1:
                raise ValueError("Select a single-sheet input workbook")
            sheet = book.worksheets[0]
            if not sheet.max_row or sheet.max_row > 501 or not sheet.max_column or sheet.max_column > 40:
                raise ValueError("Unsupported worksheet dimensions")
            output = StringIO(newline="")
            writer = csv.writer(output)
            for row in sheet.iter_rows():
                if any(c.data_type in ("e", "f") for c in row):
                    raise ValueError("Formula and error cells require a values-only export")
                writer.writerow(c.value for c in row)
            lines = [output.getvalue()]
        finally:
            book.close()
    else:
        raise ValueError("Unknown document format")
    result = "\n".join(lines)
    if not result.strip() or len(result) > FIELDS_LIMIT:
        raise ValueError("No usable text or extracted content exceeds limit")
    return result


def write_document(suffix: str, title: str, text: str) -> bytes:
    output = BytesIO()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if suffix == ".docx":
        from docx import Document
        doc = Document()
        doc.add_heading(title, 0)
        for line in lines:
            if (heading := re.match(r"^(#{1,6})\s+(.+)", line)):
                doc.add_heading(heading[2], min(len(heading[1]), 4))
            else:
                doc.add_paragraph(re.sub(r"^- (?:\[[ xX]\]\s+)?", "", line),
                                  style="List Bullet" if line.startswith("- ") else None)
        doc.save(output)
    elif suffix == ".xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
        book = Workbook()
        sheet = book.active
        sheet.title = "Results"
        rows = csv_rows(text)
        measure_columns = {"rows", "present", "numeric", "minimum", "maximum", "sum", "count", "revenue"}
        for number, row in enumerate(rows, 1):
            for column, value in enumerate(row, 1):
                typed = value
                if (number > 1 and rows[0][column - 1].casefold() in measure_columns
                        and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,3})?", value)):
                    typed = float(value) if "." in value else int(value)
                cell = sheet.cell(number, column, typed)
                if isinstance(typed, str):
                    cell.data_type = "s"
                if number == 1:
                    cell.font = Font(bold=True)
        for index, width in enumerate(map(lambda col: max(map(len, col)), zip(*rows)), 1):
            sheet.column_dimensions[get_column_letter(index)].width = min(36, max(12, width + 2))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        book.save(output)
        book.close()
    elif suffix == ".pdf":
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        styles = getSampleStyleSheet()
        if not (title + text).isascii():
            raise ValueError("This PDF writer supports ASCII text")
        flow = [Paragraph(escape(title), styles["Title"])]
        for line in lines:
            heading = re.match(r"^#{1,6}\s+(.+)", line)
            flow.extend([Paragraph(escape(heading[1] if heading else line),
                                  styles["Heading2"] if heading else styles["BodyText"]), Spacer(1, 5)])
        SimpleDocTemplate(output).build(flow)
    elif suffix == ".pptx":
        from pptx import Presentation
        deck = Presentation()
        sections = [(title, [])]
        for line in lines:
            heading = re.match(r"^#{1,6}\s+(.+)", line)
            if heading:
                sections.append((heading[1], []))
            else:
                if line.startswith("- ") and sections[-1][0] != title:
                    sections[-1][1].append(re.sub(r"^- (?:\[[ xX]\]\s+)?", "", line))
                else:
                    sections[-1][1].extend(wrap(re.sub(r"^- (?:\[[ xX]\]\s+)?", "", line), 70))
        for heading, bullets in sections:
            for i in range(0, len(bullets), 5):
                slide = deck.slides.add_slide(deck.slide_layouts[1])
                slide.shapes.title.text = heading[:100]
                body = slide.placeholders[1].text_frame
                for j, item in enumerate(bullets[i:i+5]):
                    (body.add_paragraph() if j else body.paragraphs[0]).text = item
        deck.save(output)
    else:
        raise ValueError("Unknown document format")
    return output.getvalue()
