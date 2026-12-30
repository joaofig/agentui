import io
import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from pptx import Presentation

from src.services import document_parser
from src.services.document_parser import parse_document


def _pdf_with_native_and_blank_pages() -> bytes:
    document = pymupdf.open()
    first_page = document.new_page()
    first_page.insert_text(
        (72, 72), "Native text that is long enough to bypass OCR. " * 3
    )
    document.new_page()
    content = document.tobytes()
    document.close()
    return content


def _pdf_with_two_text_pages() -> bytes:
    document = pymupdf.open()
    first_page = document.new_page()
    first_page.insert_text(
        (72, 72), "First page content is long enough to make useful chunks." * 2
    )
    second_page = document.new_page()
    second_page.insert_text((72, 72), "Second page content.")
    content = document.tobytes()
    document.close()
    return content


def _pdf_with_table() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    left, top, cell_width, cell_height = 72, 72, 90, 28
    for row in range(3):
        y = top + row * cell_height
        page.draw_line((left, y), (left + 2 * cell_width, y))
    for column in range(3):
        x = left + column * cell_width
        page.draw_line((x, top), (x, top + 2 * cell_height))
    for row, values in enumerate((["Name", "Value"], ["Count", "3"])):
        for column, value in enumerate(values):
            page.insert_text(
                (left + column * cell_width + 5, top + row * cell_height + 18),
                value,
            )
    content = document.tobytes()
    document.close()
    return content


def _pdf_with_link() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Source link")
    page.insert_link(
        {
            "kind": pymupdf.LINK_URI,
            "from": pymupdf.Rect(72, 55, 150, 78),
            "uri": "https://example.test/source",
        }
    )
    content = document.tobytes()
    document.close()
    return content


def _pptx_bytes() -> bytes:
    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[6])
    text_box = first.shapes.add_textbox(100, 100, 4000000, 500000)
    text_box.text_frame.text = "Open the source"
    text_box.text_frame.paragraphs[0].runs[
        0
    ].hyperlink.address = "https://example.test/source"
    table = first.shapes.add_table(2, 2, 100, 700000, 4000000, 900000).table
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Count"
    table.cell(1, 1).text = "3"

    second = presentation.slides.add_slide(presentation.slide_layouts[6])
    second.shapes.add_textbox(
        100, 100, 4000000, 500000
    ).text_frame.text = "Second slide content"
    stream = io.BytesIO()
    presentation.save(stream)
    return stream.getvalue()


class _CharacterEncoding:
    @staticmethod
    def encode(text: str, *, disallowed_special: tuple[str, ...] = ()) -> list[int]:
        del disallowed_special
        return [ord(character) for character in text]

    @staticmethod
    def decode(tokens: list[int]) -> str:
        return "".join(chr(token) for token in tokens)


def test_extracts_html_text_tables_links_and_metadata() -> None:
    """Parse HTML structure without executing script content or unsafe links."""
    html = b"""<!doctype html>
    <html lang="en"><head><title>Research &amp; Notes</title></head>
    <body><h1>Overview</h1><p>Read <a href="https://example.test">the source</a>.</p>
    <script>not visible()</script><a href="javascript:alert(1)">unsafe</a>
    <a href="//[">malformed</a>
    <table><tr><th>Name</th><th>Value</th></tr><tr><td>Count</td><td>3</td></tr></table>
    </body></html>"""

    parsed = parse_document(content=html, filename="research.html")

    assert parsed["metadata"]["title"] == "Research & Notes"
    assert parsed["metadata"]["language"] == "en"
    assert parsed["metadata"]["file_format"] == "html"
    assert "Overview" in parsed["content"]
    assert "not visible" not in parsed["content"]
    assert parsed["tables"] == [
        {
            "page": 0,
            "headers": ["Name", "Value"],
            "rows": [["Count", "3"]],
            "caption": None,
        }
    ]
    assert parsed["links"] == [
        {"url": "https://example.test", "text": "the source", "page": 0}
    ]


def test_renders_safe_html_and_json_output() -> None:
    """HTML output escapes extracted content and JSON output serializes a result."""
    source = b"<p>&lt;script&gt; escaped text</p>"
    html = parse_document(content=source, filename="note.html", output_format="html")
    structured = parse_document(
        content=source, filename="note.html", output_format="json"
    )

    assert html["content"] == "<p>&lt;script&gt; escaped text</p>"
    assert json.loads(structured["content"])["content"] == "<script> escaped text"


def test_extracts_selected_pptx_slides_tables_links_and_page_metadata() -> None:
    """Use one-based slide selectors and preserve slide provenance for tables."""
    source = _pptx_bytes()
    first = parse_document(content=source, filename="deck.pptx", pages="1")
    second = parse_document(
        content=source, filename="deck.pptx", pages="last-1", output_format="text"
    )

    assert first["metadata"]["page_count"] == 2
    assert first["pages_processed"] == 1
    assert first["tables"] == [
        {
            "page": 1,
            "headers": ["Name", "Value"],
            "rows": [["Count", "3"]],
            "caption": None,
        }
    ]
    assert first["links"] == [
        {
            "url": "https://example.test/source",
            "text": "Open the source",
            "page": 1,
        }
    ]
    assert second["content"] == "Slide 2\n\nSecond slide content"
    assert second["pages_processed"] == 1


def test_uses_ocr_only_for_sparse_pages_and_reports_success(monkeypatch: Any) -> None:
    """Auto OCR skips text-rich pages and records successfully OCR'd sparse pages."""
    calls: list[str] = []

    def fake_ocr(page: pymupdf.Page, language: str) -> str:
        del page
        calls.append(language)
        return "Scanned page text"

    monkeypatch.setattr(document_parser, "_ocr_page", fake_ocr)
    parsed = parse_document(
        content=_pdf_with_native_and_blank_pages(),
        filename="scanned.pdf",
        ocr_language="fra",
        extract_tables=False,
        extract_links=False,
    )

    assert calls == ["fra"]
    assert parsed["ocr_pages"] == [2]
    assert "Native text that is long enough" in parsed["content"]
    assert "Scanned page text" in parsed["content"]
    assert parsed["warnings"] == []


def test_ocr_failure_preserves_native_text_and_reports_warning(
    monkeypatch: Any,
) -> None:
    """A missing or failing OCR runtime does not discard native page text."""

    def fail_ocr(page: pymupdf.Page, language: str) -> str:
        del page, language
        raise RuntimeError("Tesseract is unavailable")

    monkeypatch.setattr(document_parser, "_ocr_page", fail_ocr)
    parsed = parse_document(
        content=_pdf_with_native_and_blank_pages(),
        filename="scanned.pdf",
        ocr="always",
        pages="1",
        extract_tables=False,
        extract_links=False,
    )

    assert "Native text that is long enough" in parsed["content"]
    assert parsed["ocr_pages"] == []
    assert parsed["warnings"] == [
        "OCR failed on page 1: RuntimeError: Tesseract is unavailable"
    ]


def test_extracts_pdf_tables_as_structured_data() -> None:
    """Extract a ruled PDF table without appending a duplicate table block."""
    parsed = parse_document(
        content=_pdf_with_table(),
        filename="table.pdf",
        ocr="never",
        extract_links=False,
    )

    assert parsed["tables"] == [
        {
            "page": 1,
            "headers": ["Name", "Value"],
            "rows": [["Count", "3"]],
            "caption": None,
        }
    ]
    assert parsed["content"].count("Name") == 1


def test_extracts_pdf_links_with_page_provenance() -> None:
    """Return PDF URI annotations with page numbers and visible anchor text."""
    parsed = parse_document(
        content=_pdf_with_link(),
        filename="source.pdf",
        ocr="never",
        extract_tables=False,
    )

    assert parsed["links"] == [
        {
            "url": "https://example.test/source",
            "text": "Source link",
            "page": 1,
        }
    ]


def test_chunks_are_bounded_and_keep_page_provenance(monkeypatch: Any) -> None:
    """Chunk limits use the tokenizer and page boundaries remain explicit."""
    monkeypatch.setattr(document_parser, "_get_tokenizer", _CharacterEncoding)
    source = "café 東京 abcdefghijklmno\n\nsecond paragraph text"
    parsed = parse_document(
        content=source.encode(),
        filename="notes.txt",
        output_format="chunks",
        chunk_size=12,
        chunk_overlap=3,
    )

    assert parsed["token_count"] == len(source)
    assert parsed["chunks"]
    assert all(chunk["token_count"] <= 12 for chunk in parsed["chunks"])
    assert all("�" not in chunk["text"] for chunk in parsed["chunks"])
    assert all(
        chunk["page_start"] == chunk["page_end"] == 0 for chunk in parsed["chunks"]
    )
    assert parsed["chunks"][0]["text"][-3:] == parsed["chunks"][1]["text"][:3]


def test_pdf_chunks_do_not_cross_page_boundaries(monkeypatch: Any) -> None:
    """Each PDF page produces chunks with matching one-based page bounds."""
    monkeypatch.setattr(document_parser, "_get_tokenizer", _CharacterEncoding)
    parsed = parse_document(
        content=_pdf_with_two_text_pages(),
        filename="pages.pdf",
        output_format="chunks",
        ocr="never",
        extract_tables=False,
        extract_links=False,
        chunk_size=20,
        chunk_overlap=2,
    )

    assert parsed["chunks"]
    assert {chunk["page_start"] for chunk in parsed["chunks"]} == {1, 2}
    assert all(chunk["page_start"] == chunk["page_end"] for chunk in parsed["chunks"])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ocr": "sometimes"},
        {"ocr_language": ""},
        {"chunk_size": 0},
        {"chunk_size": 4, "chunk_overlap": 4},
        {"pages": "1", "filename": "note.html"},
    ],
)
def test_rejects_invalid_core_options(kwargs: dict[str, Any]) -> None:
    """Reject invalid OCR, chunk sizing, and page selection options."""
    options = {"content": b"text", "filename": "note.txt"}
    options.update(kwargs)

    with pytest.raises(ValueError):
        parse_document(**options)


def test_chunking_fails_without_local_tokenizer_data(monkeypatch: Any) -> None:
    """Do not trigger an implicit network fetch when tokenizer cache is absent."""
    monkeypatch.setattr(
        document_parser, "_encoding_cache_path", lambda: Path("/missing")
    )
    monkeypatch.setitem(
        document_parser.tiktoken.__dict__,
        "get_encoding",
        lambda name: pytest.fail(f"Unexpected tokenizer load: {name}"),
    )

    with pytest.raises(RuntimeError, match="not cached locally"):
        parse_document(
            content=b"text",
            filename="note.txt",
            output_format="chunks",
        )
