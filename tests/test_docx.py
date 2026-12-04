import io
import unittest

from docx import Document

from src.services.docx import extract_docx_paragraphs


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


if __name__ == "__main__":
    unittest.main()
