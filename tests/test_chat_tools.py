import io
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pymupdf
from docx import Document
from haystack.tools.errors import ToolInvocationError

from src.dtos.rag_document import RagDocumentDTO
from src.tools.chat_tools import read_document


def _pdf_bytes() -> bytes:
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "A PDF paragraph with enough characters.")
        return pdf.tobytes()


def _docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("A DOCX paragraph with enough characters.")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _document(content_type: str) -> RagDocumentDTO:
    return RagDocumentDTO(
        rag_doc_id=23,
        org_id=7,
        title="Research report",
        content_type=content_type,
    )


class ReadDocumentTests(unittest.IsolatedAsyncioTestCase):
    def test_exposes_title_parameter_in_tool_schema(self) -> None:
        """Describe the title expected by the document-reading tool."""
        self.assertEqual(read_document.name, "read_document")
        self.assertEqual(
            read_document.parameters,
            {
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "the document title",
                    }
                },
                "required": ["title"],
                "type": "object",
            },
        )

    async def test_reads_paragraphs_from_pdf(self) -> None:
        """Return extracted PDF paragraphs and load content by document owner."""
        document = _document("application/pdf")
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(return_value=_pdf_bytes())

        with patch(
            "src.tools.chat_tools.RagDocumentRepository", return_value=repository
        ):
            paragraphs = await read_document.invoke_async(title=document.title)

        self.assertEqual(
            paragraphs,
            [{"page": 1, "text": "A PDF paragraph with enough characters."}],
        )
        repository.load_title.assert_awaited_once_with(document.title)
        repository.load_content.assert_awaited_once_with(
            rag_doc_id=document.rag_doc_id,
            org_id=document.org_id,
        )

    async def test_reads_paragraphs_from_docx(self) -> None:
        """Return extracted DOCX paragraphs from the stored document bytes."""
        document = _document(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(return_value=_docx_bytes())

        with patch(
            "src.tools.chat_tools.RagDocumentRepository", return_value=repository
        ):
            paragraphs = await read_document.invoke_async(title=document.title)

        self.assertEqual(
            paragraphs,
            [{"page": 0, "text": "A DOCX paragraph with enough characters."}],
        )
        repository.load_content.assert_awaited_once_with(
            rag_doc_id=document.rag_doc_id,
            org_id=document.org_id,
        )

    async def test_returns_empty_list_when_title_is_not_found(self) -> None:
        """Return no paragraphs and skip content loading for an unknown title."""
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=None)
        repository.load_content = AsyncMock()

        with patch(
            "src.tools.chat_tools.RagDocumentRepository", return_value=repository
        ):
            paragraphs = await read_document.invoke_async(title="Missing report")

        self.assertEqual(paragraphs, [])
        repository.load_title.assert_awaited_once_with("Missing report")
        repository.load_content.assert_not_awaited()

    async def test_returns_empty_list_when_document_content_is_missing(self) -> None:
        """Return no paragraphs when the stored document has no content bytes."""
        document = _document("application/pdf")
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(return_value=None)

        with patch(
            "src.tools.chat_tools.RagDocumentRepository", return_value=repository
        ):
            paragraphs = await read_document.invoke_async(title=document.title)

        self.assertEqual(paragraphs, [])
        repository.load_content.assert_awaited_once_with(
            rag_doc_id=document.rag_doc_id,
            org_id=document.org_id,
        )

    async def test_returns_empty_list_for_unsupported_content_type(self) -> None:
        """Return no paragraphs for a type that the tool cannot extract."""
        document = _document("text/plain")
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(return_value=b"plain text")

        with patch(
            "src.tools.chat_tools.RagDocumentRepository", return_value=repository
        ):
            paragraphs = await read_document.invoke_async(title=document.title)

        self.assertEqual(paragraphs, [])

    async def test_propagates_repository_failures(self) -> None:
        """Propagate database errors rather than hiding repository failures."""
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(side_effect=RuntimeError("database error"))
        repository.load_content = AsyncMock()

        with (
            patch(
                "src.tools.chat_tools.RagDocumentRepository",
                return_value=repository,
            ),
            self.assertRaisesRegex(ToolInvocationError, "database error"),
        ):
            await read_document.invoke_async(title="Research report")

        repository.load_content.assert_not_awaited()

    async def test_propagates_content_repository_failures(self) -> None:
        """Propagate errors raised while loading stored document bytes."""
        document = _document("application/pdf")
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(side_effect=RuntimeError("content error"))

        with (
            patch(
                "src.tools.chat_tools.RagDocumentRepository",
                return_value=repository,
            ),
            self.assertRaisesRegex(ToolInvocationError, "content error"),
        ):
            await read_document.invoke_async(title=document.title)


if __name__ == "__main__":
    unittest.main()
