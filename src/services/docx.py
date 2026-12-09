import io

from beartype import beartype
from docx import Document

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
