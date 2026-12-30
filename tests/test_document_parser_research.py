import base64
import io
import json
from typing import Any

import openpyxl
import pymupdf
import pytest
from docx import Document
from docx.shared import Inches
from pptx import Presentation

from src.services import document_parser
from src.services.document_parser import parse_document


def _png_bytes() -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2, 2), 0)
    pixmap.clear_with(255)
    return pixmap.tobytes("png")


def _pdf_with_images() -> bytes:
    document = pymupdf.open()
    document.new_page()
    second_page = document.new_page()
    second_page.insert_image(pymupdf.Rect(10, 10, 40, 40), stream=_png_bytes())
    content = document.tobytes()
    document.close()
    return content


def _docx_with_image() -> bytes:
    document = Document()
    document.add_picture(io.BytesIO(_png_bytes()), width=Inches(1))
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _pptx_with_image_and_notes() -> bytes:
    presentation = Presentation()
    presentation.slides.add_slide(presentation.slide_layouts[6])
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_picture(io.BytesIO(_png_bytes()), 100, 100, width=1000000)
    slide.notes_slide.notes_text_frame.text = "Speaker notes for slide two."
    stream = io.BytesIO()
    presentation.save(stream)
    return stream.getvalue()


def _xlsx_with_formula() -> bytes:
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = "Totals"
    worksheet["A1"] = 2
    worksheet["A2"] = 3
    worksheet["A3"] = "=SUM(A1:A2)"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


class _CharacterEncoding:
    @staticmethod
    def encode(text: str, *, disallowed_special: tuple[str, ...] = ()) -> list[int]:
        del disallowed_special
        return [ord(character) for character in text]

    @staticmethod
    def decode(tokens: list[int]) -> str:
        return "".join(chr(token) for token in tokens)


@pytest.mark.parametrize(
    ("filename", "source", "page"),
    [
        ("scan.pdf", _pdf_with_images, 2),
        ("image.docx", _docx_with_image, 0),
        ("slides.pptx", _pptx_with_image_and_notes, 2),
    ],
)
def test_extracts_opt_in_images_as_base64_with_provenance(
    filename: str, source: Any, page: int
) -> None:
    """Return embedded images as base64 and keep their source page provenance."""
    parsed = parse_document(
        content=source(),
        filename=filename,
        pages="2" if filename.endswith((".pdf", ".pptx")) else "all",
        extract_images=True,
        extract_tables=False,
        extract_links=False,
        ocr="never",
    )

    assert parsed["images"] == [
        {
            "page": page,
            "format": "png",
            "data_base64": base64.b64encode(_png_bytes()).decode("ascii"),
        }
    ]


def test_extracts_latex_and_spreadsheet_formulas_with_source_locations() -> None:
    """Extract literal math delimiters and formula expressions without OCR claims."""
    markdown = parse_document(
        content=b"Equation $x^2 + y^2 = z^2$ and display $$E=mc^2$$.",
        filename="equations.md",
        extract_formulas=True,
    )
    workbook = parse_document(
        content=_xlsx_with_formula(),
        filename="calculation.xlsx",
        extract_formulas=True,
    )

    assert [item["formula"] for item in markdown["formulas"]] == [
        "x^2 + y^2 = z^2",
        "E=mc^2",
    ]
    assert all(item["kind"] == "latex" for item in markdown["formulas"])
    assert all(item["page"] == 0 for item in markdown["formulas"])
    assert workbook["formulas"] == [
        {
            "formula": "=SUM(A1:A2)",
            "kind": "spreadsheet",
            "source": "calculation.xlsx",
            "page": 0,
            "location": "Totals!A3",
        }
    ]


def test_schema_extraction_converts_values_and_reports_missing_or_ambiguous() -> None:
    """Extract labeled scalar values conservatively with evidence and statuses."""
    parsed = parse_document(
        content=(
            b"Vendor: Acme Corp\nTotal: 42.50\nFlag: yes\n"
            b"Date: 2026-03-04\nRepeated: first\nRepeated: second"
        ),
        filename="invoice.txt",
        schema={
            "vendor": "string",
            "total": {"type": "number"},
            "flag": "boolean",
            "date": "date",
            "repeated": "string",
            "missing": "integer",
        },
    )

    fields = parsed["extracted_fields"]
    assert fields["vendor"] == {
        "value": "Acme Corp",
        "status": "found",
        "evidence": ["Vendor: Acme Corp"],
        "confidence": None,
    }
    assert fields["total"]["value"] == 42.5
    assert fields["flag"]["value"] is True
    assert fields["date"]["value"] == "2026-03-04"
    assert fields["repeated"]["status"] == "ambiguous"
    assert fields["repeated"]["value"] is None
    assert fields["missing"]["status"] == "missing"
    assert fields["missing"]["confidence"] is None


def test_schema_extracts_table_backed_arrays_and_serializes_as_json() -> None:
    """Map a detected table to a typed array and include it in JSON output."""
    parsed = parse_document(
        content=b"Product,Quantity\nWidget,2\nGadget,3\n",
        filename="items.csv",
        output_format="json",
        schema={
            "line_items": {
                "type": "array",
                "items": {"product": "string", "quantity": "integer"},
            }
        },
        extract_tables=False,
    )

    field = parsed["extracted_fields"]["line_items"]
    assert field["value"] == [
        {"product": "Widget", "quantity": 2},
        {"product": "Gadget", "quantity": 3},
    ]
    assert field["status"] == "found"
    assert field["evidence"]
    assert "tables" not in parsed
    serialized = json.loads(parsed["content"])
    assert serialized["extracted_fields"] == parsed["extracted_fields"]


@pytest.mark.parametrize(
    "schema",
    [
        [],
        {"field": "unsupported"},
        {"items": {"type": "array"}},
        {"": "string"},
    ],
)
def test_rejects_malformed_or_unsupported_schema(schema: Any) -> None:
    """Reject schema shapes that the local rule-based extractor cannot validate."""
    with pytest.raises(ValueError):
        parse_document(content=b"Value: 1", filename="record.txt", schema=schema)


def test_pptx_speaker_notes_are_opt_in_and_keep_slide_provenance() -> None:
    """Expose speaker notes only when requested and attach the one-based slide."""
    source = _pptx_with_image_and_notes()
    default = parse_document(
        content=source,
        filename="notes.pptx",
        pages="2",
        extract_tables=False,
        extract_links=False,
    )
    with_notes = parse_document(
        content=source,
        filename="notes.pptx",
        pages="2",
        extract_notes=True,
        extract_tables=False,
        extract_links=False,
    )

    assert "notes" not in default
    assert with_notes["notes"] == [{"page": 2, "text": "Speaker notes for slide two."}]
    assert "Speaker notes for slide two." in with_notes["content"]


def test_chunks_include_source_section_and_preserve_token_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prefer sentence boundaries and retain source and heading provenance."""
    monkeypatch.setattr(document_parser, "_get_tokenizer", _CharacterEncoding)
    document = Document()
    document.add_heading("Findings", level=1)
    document.add_paragraph("First sentence is useful. Second sentence is distinct.")
    document.add_paragraph("A final sentence completes the section.")
    stream = io.BytesIO()
    document.save(stream)

    parsed = parse_document(
        content=stream.getvalue(),
        filename="findings.docx",
        output_format="chunks",
        chunk_size=40,
        chunk_overlap=2,
        extract_tables=False,
        extract_links=False,
    )

    assert parsed["chunks"]
    assert all(chunk["source"] == "findings.docx" for chunk in parsed["chunks"])
    assert all(chunk["section"] == "Findings" for chunk in parsed["chunks"])
    assert all(chunk["token_count"] <= 40 for chunk in parsed["chunks"])
    assert any(
        "First sentence is useful." in chunk["text"] for chunk in parsed["chunks"]
    )
