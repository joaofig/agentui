import io
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pymupdf
from docx import Document
from haystack.tools.errors import ToolInvocationError

from src.dtos.rag_document import RagDocumentDTO
from src.tools.chat_tools import fetch_url, read_document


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

    async def test_reads_markdown_blocks_and_preserves_formatting(self) -> None:
        """Return separately extracted Markdown blocks with unknown page zero."""
        document = _document("text/markdown")
        markdown = (
            "# Research\n\n"
            "A **formatted** paragraph.\n\n"
            "```python\n"
            "first_line()\n\n"
            "second_line()\n"
            "```"
        )
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(return_value=markdown.encode())

        with patch(
            "src.tools.chat_tools.RagDocumentRepository", return_value=repository
        ):
            paragraphs = await read_document.invoke_async(title=document.title)

        self.assertEqual(
            paragraphs,
            [
                {"page": 0, "text": "# Research"},
                {"page": 0, "text": "A **formatted** paragraph."},
                {
                    "page": 0,
                    "text": "```python\nfirst_line()\n\nsecond_line()\n```",
                },
            ],
        )
        repository.load_content.assert_awaited_once_with(
            rag_doc_id=document.rag_doc_id,
            org_id=document.org_id,
        )

    async def test_rejects_malformed_markdown_content(self) -> None:
        """Surface Markdown decoding failures through the tool invocation."""
        document = _document("text/markdown")
        repository = SimpleNamespace()
        repository.load_title = AsyncMock(return_value=document)
        repository.load_content = AsyncMock(return_value=b"\xff")

        with (
            patch(
                "src.tools.chat_tools.RagDocumentRepository",
                return_value=repository,
            ),
            self.assertRaisesRegex(ToolInvocationError, "Markdown"),
        ):
            await read_document.invoke_async(title=document.title)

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


class FetchUrlTests(unittest.IsolatedAsyncioTestCase):
    def test_exposes_url_parameter_in_tool_schema(self) -> None:
        """Describe the URL expected by the page-fetching tool."""
        self.assertEqual(fetch_url.name, "fetch_url")
        self.assertEqual(
            fetch_url.parameters,
            {
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The HTTP or HTTPS URL of the page to fetch.",
                    }
                },
                "required": ["url"],
                "type": "object",
            },
        )

    async def test_returns_page_text_without_markup_or_styles(self) -> None:
        """Extract visible text, decode entities, and omit CSS and scripts."""
        html = """
        <html>
          <head><title>Hidden title</title><style>body { color: red; }</style></head>
          <body><main><h1>Research &amp; results</h1>
            <p>Hello <strong>careful</strong> readers.</p>
            <div style="color: blue">Visible text</div>
            <script>ignoreThisScript()</script>
          </main></body>
        </html>
        """
        async_client = httpx.AsyncClient
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, text=html, request=request)
        )

        with patch(
            "src.tools.chat_tools.httpx.AsyncClient",
            side_effect=lambda **kwargs: async_client(transport=transport, **kwargs),
        ) as client_factory:
            text = await fetch_url.invoke_async(url="https://example.com/article")

        self.assertEqual(
            text,
            "Research & results\nHello careful readers.\nVisible text",
        )
        client_factory.assert_called_once_with(follow_redirects=True, timeout=15.0)

    async def test_follows_redirects(self) -> None:
        """Follow a page redirect before extracting its text."""
        requested_urls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requested_urls.append(str(request.url))
            if request.url.path == "/old":
                return httpx.Response(
                    302,
                    headers={"Location": "/new"},
                    request=request,
                )
            return httpx.Response(200, text="<p>New page</p>", request=request)

        async_client = httpx.AsyncClient
        transport = httpx.MockTransport(handler)
        with patch(
            "src.tools.chat_tools.httpx.AsyncClient",
            side_effect=lambda **kwargs: async_client(transport=transport, **kwargs),
        ):
            text = await fetch_url.invoke_async(url="https://example.com/old")

        self.assertEqual(
            requested_urls,
            [
                "https://example.com/old",
                "https://example.com/new",
            ],
        )
        self.assertEqual(text, "New page")

    async def test_propagates_http_errors(self) -> None:
        """Report unsuccessful HTTP responses rather than hiding them."""
        async_client = httpx.AsyncClient
        transport = httpx.MockTransport(
            lambda request: httpx.Response(404, request=request)
        )

        with (
            patch(
                "src.tools.chat_tools.httpx.AsyncClient",
                side_effect=lambda **kwargs: async_client(
                    transport=transport, **kwargs
                ),
            ),
            self.assertRaisesRegex(ToolInvocationError, "404"),
        ):
            await fetch_url.invoke_async(url="https://example.com/missing")


class FetchUrlRegistrationTests(unittest.TestCase):
    def test_chat_agent_registers_fetch_url_tool(self) -> None:
        """Make the page-fetching tool available to the chat agent."""
        from src.services.chat_agent import ChatAgent

        with (
            patch("src.services.chat_agent.Messenger"),
            patch("src.services.chat_agent.get_org_id", return_value=7),
            patch("src.services.chat_agent.get_user_id", return_value=11),
            patch("src.services.chat_agent.RagService"),
            patch("src.services.chat_agent.SkillToolset"),
            patch("src.services.chat_agent.create_mojeek_search_tool"),
            patch("src.services.chat_agent.OpenAIChatGenerator"),
            patch("src.services.chat_agent.Secret.from_env_var"),
            patch("src.services.chat_agent.PythonTool"),
            patch("src.services.chat_agent.Agent") as agent_class,
        ):
            ChatAgent(skill_store=Mock())

        self.assertIn(fetch_url, agent_class.call_args.kwargs["tools"])


if __name__ == "__main__":
    unittest.main()
