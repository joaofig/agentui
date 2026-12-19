import asyncio
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Annotated

import httpx
import pymupdf
from haystack.tools import tool

from src.repositories.postgres.rag_document import RagDocumentRepository
from src.services.docx import extract_docx_paragraphs
from src.services.markdown import extract_markdown_blocks
from src.services.pdf import extract_pdf_paragraphs

# ---------------------------------------------------------------------------
# Tools — plain functions; type hints + Annotated docs become the JSON schema
# ---------------------------------------------------------------------------


class _PageTextParser(HTMLParser):
    _BLOCK_TAGS = {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
    _IGNORED_TAGS = {"head", "script", "style", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._text: list[str] = []
        self._ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._ignored_tags:
            if tag in self._IGNORED_TAGS:
                self._ignored_tags.append(tag)
            return
        if tag in self._IGNORED_TAGS:
            self._ignored_tags.append(tag)
        elif tag in self._BLOCK_TAGS:
            self._text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_tags:
            if tag == self._ignored_tags[-1]:
                self._ignored_tags.pop()
            return
        if tag in self._BLOCK_TAGS:
            self._text.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored_tags:
            self._text.append(data)

    def get_text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self._text).splitlines())
        return "\n".join(line for line in lines if line)


@tool
def get_current_time() -> str:
    """Return the current UTC date and time in ISO 8601 format."""
    return datetime.now(UTC).isoformat()


@tool
async def fetch_url(
    url: Annotated[str, "The HTTP or HTTPS URL of the page to fetch."],
) -> str:
    """Fetch a web page and return its readable text without HTML or CSS.

    Args:
        url: The HTTP or HTTPS URL of the page to fetch.

    Returns:
        The visible page text with HTML markup, styles, and scripts removed.
    """
    async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
        response = await client.get(url)
        response.raise_for_status()

    parser = _PageTextParser()
    parser.feed(response.text)
    parser.close()
    return parser.get_text()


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
        document is available. Markdown records use page zero and retain
        their original formatting.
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

                case "text/markdown":
                    blocks = await asyncio.to_thread(extract_markdown_blocks, document)
                    return [{"page": 0, "text": block} for block in blocks]
    return []
