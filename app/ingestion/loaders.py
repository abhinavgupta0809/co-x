# gives us readers for the three document types. 
# JSON will have its own processing 
# because it's structured data rather than a normal document.

import json
from pathlib import Path

from docx import Document as WordDocument
from docx.table import Table as WordTable
from openpyxl import load_workbook
from pypdf import PdfReader

from app.ingestion.models import Document


def load_txt(file_path: Path) -> str:
    return file_path.read_text(encoding="utf-8")


def load_pdf(file_path: Path) -> str:
    reader = PdfReader(file_path)

    text = "".join((page.extract_text() or "") + "\n" for page in reader.pages)

    # pypdf returns a bullet drawn from a symbol font as DEL plus a space;
    # restore it as a bullet on its own line so the text matches what the
    # old reader gave the entity extractor.
    return text.replace("\x7f ", "\u2022\n")


def load_docx(file_path: Path) -> str:
    doc = WordDocument(file_path)

    lines = []

    # iter_inner_content yields paragraphs and tables in document order,
    # so a table stays where the author put it.
    for block in doc.iter_inner_content():
        if isinstance(block, WordTable):
            for row in block.rows:
                lines.append(" | ".join(cell.text.strip() for cell in row.cells))
        elif block.text.strip():
            lines.append(block.text)

    return "\n".join(lines)


def load_xlsx(file_path: Path) -> str:
    workbook = load_workbook(file_path, data_only=True, read_only=True)

    lines = []

    for sheet in workbook.worksheets:
        lines.append(f"Sheet: {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if value is None else str(value) for value in row]
            if any(cells):
                lines.append(" | ".join(cells))

    workbook.close()

    return "\n".join(lines)


def load_json(file_path: Path):
    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def load_file(file_path: Path) -> str:
    extension = file_path.suffix.lower()

    if extension == ".txt":
        return load_txt(file_path)

    elif extension == ".pdf":
        return load_pdf(file_path)

    elif extension == ".docx":
        return load_docx(file_path)

    elif extension == ".xlsx":
        return load_xlsx(file_path)

    else:
        raise ValueError(f"Unsupported file type: {extension}")
    