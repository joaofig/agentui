from datetime import UTC, datetime
from typing import Annotated

import pymupdf
from haystack.tools import tool

from src.repositories.postgres.rag_document import RagDocumentRepository
from src.services.docx import extract_docx_paragraphs
from src.services.pdf import extract_pdf_paragraphs

# ---------------------------------------------------------------------------
# Tools — plain functions; type hints + Annotated docs become the JSON schema
# ---------------------------------------------------------------------------


@tool
def get_current_time() -> str:
    """Return the current UTC date and time in ISO 8601 format."""
    return datetime.now(UTC).isoformat()


@tool(
    name="read_document",
    description="Read a document and return its paragraphs as a list of strings",
)
async def read_document(
    title: Annotated[str, "the document title"],
) -> list[dict[str, int | str]]:
    """Read a supported document and return its extracted paragraphs.

    Args:
        title: The title of the document to read.

    Returns:
        Extracted paragraph records, or an empty list when no supported
        document is available.
    """
    repo = RagDocumentRepository()
    doc = await repo.load_title(title)
    if doc is not None:
        document = await repo.load_content(rag_doc_id=doc.rag_doc_id, org_id=doc.org_id)
        if document is not None:
            match doc.content_type:
                case "application/pdf":
                    pdf: pymupdf.PdfDocument = pymupdf.open(
                        stream=document, filetype="pdf"
                    )
                    return extract_pdf_paragraphs(pdf)

                case (
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                ):
                    return extract_docx_paragraphs(document)
    return []
