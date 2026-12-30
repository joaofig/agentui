import io
from pathlib import Path

import openpyxl
import pymupdf
import pytest
from docx import Document

from src.services.document_parser import parse_document


def _pdf_bytes() -> bytes:
    document = pymupdf.open()
    document.set_metadata(
        {"title": "Research Notes", "author": "A. Author", "subject": "Testing"}
    )
    first_page = document.new_page()
    first_page.insert_text((72, 72), "First page text.")
    document.new_page()
    third_page = document.new_page()
    third_page.insert_text((72, 72), "Third page text.")
    content = document.tobytes()
    document.close()
    return content


def _docx_bytes() -> bytes:
    document = Document()
    document.core_properties.title = "DOCX title"
    document.add_heading("Overview", level=1)
    document.add_paragraph("DOCX body — café 東京.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Count"
    table.cell(1, 1).text = "3"
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _xlsx_bytes() -> bytes:
    workbook = openpyxl.Workbook()
    workbook.properties.title = "Workbook title"
    workbook.properties.creator = "Workbook author"
    worksheet = workbook["Sheet"]
    worksheet.title = "Summary"
    worksheet.append(["Name", "Value"])
    worksheet.append(["café 東京", 3])
    second_sheet = workbook.create_sheet("Empty sheet")
    second_sheet.append([None])
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def test_extracts_selected_pdf_pages_and_metadata() -> None:
    """Preserve page numbering, empty pages, and available PDF metadata."""
    parsed = parse_document(
        content=_pdf_bytes(), filename="research.pdf", pages="2-3", ocr="never"
    )

    assert parsed["content"] == "## Page 2\n\n\n\n## Page 3\n\nThird page text."
    assert parsed["pages_processed"] == 2
    assert parsed["ocr_pages"] == []
    assert parsed["warnings"] == []
    assert parsed["metadata"] == {
        "title": "Research Notes",
        "author": "A. Author",
        "subject": "Testing",
        "creation_date": None,
        "page_count": 3,
        "language": None,
        "file_format": "pdf",
        "file_size_bytes": len(_pdf_bytes()),
    }


def test_supports_pdf_last_page_selection_and_text_output() -> None:
    """Select the last pages and omit Markdown page headings in text output."""
    parsed = parse_document(
        content=_pdf_bytes(),
        filename="research.pdf",
        pages="last-1",
        output_format="text",
        ocr="never",
    )

    assert parsed["content"] == "Third page text."
    assert parsed["pages_processed"] == 1


def test_extracts_docx_paragraphs_and_tables_in_order() -> None:
    """Render DOCX headings and tables while retaining Unicode text."""
    parsed = parse_document(content=_docx_bytes(), filename="report.docx")

    assert parsed["content"] == (
        "# Overview\n\n"
        "DOCX body — café 東京.\n\n"
        "| Name | Value |\n| --- | --- |\n| Count | 3 |"
    )
    assert parsed["metadata"]["title"] == "DOCX title"
    assert parsed["metadata"]["page_count"] is None
    assert parsed["pages_processed"] == 0


def test_extracts_xlsx_sheets_and_metadata() -> None:
    """Render worksheet names and cell values without inventing page numbers."""
    parsed = parse_document(content=_xlsx_bytes(), filename="report.xlsx")

    assert parsed["content"] == (
        "## Summary\n\n"
        "| Name | Value |\n| --- | --- |\n| café 東京 | 3 |\n\n"
        "## Empty sheet"
    )
    assert parsed["metadata"]["title"] == "Workbook title"
    assert parsed["metadata"]["author"] == "Workbook author"
    assert parsed["metadata"]["page_count"] is None


@pytest.mark.parametrize(
    ("filename", "file_content", "expected_format", "expected_content"),
    [
        ("notes.md", "# Notes\n\nCafé.", "markdown", "# Notes\n\nCafé."),
        ("notes.txt", "Plain text — 東京.", "txt", "Plain text — 東京."),
        (
            "records.csv",
            'Name,Value\n"Smith, Jane",4\n',
            "csv",
            "| Name | Value |\n| --- | --- |\n| Smith, Jane | 4 |",
        ),
    ],
)
def test_parses_utf8_text_and_csv_from_file(
    tmp_path: Path,
    filename: str,
    file_content: str,
    expected_format: str,
    expected_content: str,
) -> None:
    """Parse UTF-8 text formats and report file metadata consistently."""
    path = tmp_path / filename
    path.write_text(file_content, encoding="utf-8")

    parsed = parse_document(file_path=path)

    assert parsed["content"] == expected_content
    assert parsed["metadata"]["file_format"] == expected_format
    assert parsed["metadata"]["file_size_bytes"] == path.stat().st_size
    assert parsed["metadata"]["page_count"] is None


def test_parses_raw_markdown_bytes_as_plain_text() -> None:
    """Accept raw bytes when a supported filename is provided."""
    parsed = parse_document(
        content=b"# Notes\n\nCaf\xc3\xa9.",
        filename="notes.markdown",
        output_format="text",
    )

    assert parsed["content"] == "# Notes\n\nCafé."
    assert parsed["metadata"]["file_format"] == "markdown"


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"file_path": Path("document.txt"), "content": b"text"},
        {"content": b"text"},
        {"content": b"text", "filename": "document.bin"},
        {"content": b"text", "filename": "document.txt", "output_format": "yaml"},
        {"content": b"text", "filename": "document.txt", "pages": "1"},
        {"content": _pdf_bytes(), "filename": "document.pdf", "pages": "0"},
        {"content": _pdf_bytes(), "filename": "document.pdf", "pages": "2-1"},
    ],
)
def test_rejects_invalid_input_and_options(kwargs: dict[str, object]) -> None:
    """Reject ambiguous sources, unsupported formats, and invalid selectors."""
    with pytest.raises(ValueError):
        parse_document(**kwargs)


def test_rejects_non_pdf_page_selection() -> None:
    """Do not report page selections for formats without reliable pagination."""
    with pytest.raises(ValueError, match="only supported for PDF"):
        parse_document(content=b"text", filename="document.txt", pages="all,1")
