import io
from typing import Annotated

from beartype import beartype
from docx import Document
from haystack.tools import tool
from nicegui import ui

from src.services.text import clean_block


@beartype
def extract_docx_paragraphs(
    content: bytes, min_chars: int = 20
) -> list[dict[str, int | str]]:
    """Extract eligible body paragraphs from a DOCX byte stream.

    Args:
        content: The complete DOCX file contents.
        min_chars: The minimum normalized paragraph length to include.

    Returns:
        Paragraph records in document order with an unknown page number of zero.
    """
    document = Document(io.BytesIO(content))
    paragraphs = []
    for paragraph in document.paragraphs:
        text = clean_block(paragraph.text)
        if len(text) >= min_chars:
            paragraphs.append({"page": 0, "text": text})
    return paragraphs


@tool
def save_docx(
    filename: Annotated[str, "the document file name"],
    title: Annotated[str, "the document title"],
    paragraphs: Annotated[list[str], "the list of paragraphs"],
) -> None:
    """Create a DOCX file from a list of paragraphs."""
    document = Document()
    document.add_heading(title, 0)
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)

    output = io.BytesIO()
    document.save(output)
    doc_data = output.getvalue()
    ui.download.content(doc_data, filename=filename)
