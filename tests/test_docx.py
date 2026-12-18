import io
import unittest

from docx import Document

from src.services.docx import create_docx, extract_docx_paragraphs


def _document_bytes() -> bytes:
    document = Document()
    document.add_paragraph("  First   body paragraph\nwith enough characters.  ")
    document.add_paragraph("Unicode café text — 東京 characters are preserved.")
    document.add_paragraph("1234567890123456789")
    document.add_paragraph("")
    document.add_paragraph("12345678901234567890")
    document.sections[0].header.paragraphs[
        0
    ].text = "Header text is not part of body paragraphs."
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Table text is not part of body paragraphs."
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


class ExtractDocxParagraphsTests(unittest.TestCase):
    def test_extracts_normalized_body_paragraphs_in_order(self) -> None:
        """Normalize eligible body paragraphs and exclude other document content."""
        self.assertEqual(
            extract_docx_paragraphs(_document_bytes()),
            [
                {"page": 0, "text": "First body paragraph with enough characters."},
                {
                    "page": 0,
                    "text": "Unicode café text — 東京 characters are preserved.",
                },
                {"page": 0, "text": "12345678901234567890"},
            ],
        )

    def test_respects_custom_minimum_length(self) -> None:
        """Include shorter paragraphs when the minimum length is lowered."""
        self.assertEqual(
            extract_docx_paragraphs(_document_bytes(), min_chars=0),
            [
                {"page": 0, "text": "First body paragraph with enough characters."},
                {
                    "page": 0,
                    "text": "Unicode café text — 東京 characters are preserved.",
                },
                {"page": 0, "text": "1234567890123456789"},
                {"page": 0, "text": ""},
                {"page": 0, "text": "12345678901234567890"},
            ],
        )

    def test_returns_empty_list_for_document_without_paragraphs(self) -> None:
        """Return no records when the document body has no paragraphs."""
        stream = io.BytesIO()
        Document().save(stream)
        self.assertEqual(extract_docx_paragraphs(stream.getvalue()), [])


class CreateDocxTests(unittest.TestCase):
    def test_exposes_tool_schema(self) -> None:
        """Describe the title and paragraphs parameters to the LLM."""
        self.assertEqual(create_docx.name, "create_docx")
        self.assertEqual(
            create_docx.parameters,
            {
                "properties": {
                    "title": {"type": "string", "description": "the document title"},
                    "paragraphs": {
                        "items": {"type": "string"},
                        "type": "array",
                        "description": "the list of paragraphs",
                    },
                },
                "required": ["title", "paragraphs"],
                "type": "object",
            },
        )

    def test_creates_document_with_title_and_paragraphs(self) -> None:
        """Write the title as a heading followed by each paragraph in order."""
        content = create_docx.invoke(
            title="Report", paragraphs=["First paragraph.", "Second — café 東京."]
        )
        document = Document(io.BytesIO(content))
        self.assertEqual(
            [(p.style.name, p.text) for p in document.paragraphs],
            [
                ("Title", "Report"),
                ("Normal", "First paragraph."),
                ("Normal", "Second — café 東京."),
            ],
        )

    def test_creates_document_with_only_title(self) -> None:
        """Create a valid document holding only the title for no paragraphs."""
        content = create_docx.invoke(title="Empty", paragraphs=[])
        self.assertIsInstance(content, bytes)
        document = Document(io.BytesIO(content))
        self.assertEqual([p.text for p in document.paragraphs], ["Empty"])


if __name__ == "__main__":
    unittest.main()
