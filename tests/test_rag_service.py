import io
import threading
import unittest
import zipfile
from unittest.mock import AsyncMock, patch
from xml.sax.saxutils import escape

import pymupdf
from docx import Document
from ebooklib import epub
from pptx import Presentation
from pptx.util import Inches

from src.dtos.rag_document import RagDocumentDTO
from src.services import rag_service as rag_service_module
from src.services.rag_service import RagService


def _docx_bytes(paragraphs: tuple[str, ...]) -> bytes:
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _pdf_bytes(text: str) -> bytes:
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), text)
        return document.tobytes()


def _pptx_bytes(slide_texts: tuple[str | None, ...]) -> bytes:
    presentation = Presentation()
    blank_layout = presentation.slide_layouts[6]
    for text in slide_texts:
        slide = presentation.slides.add_slide(blank_layout)
        if text is not None:
            slide.shapes.add_textbox(
                Inches(1), Inches(1), Inches(5), Inches(1)
            ).text = text
    stream = io.BytesIO()
    presentation.save(stream)
    return stream.getvalue()


def _epub_bytes(section_texts: tuple[str | None, ...]) -> bytes:
    book = epub.EpubBook()
    book.set_identifier("rag-test-book")
    book.set_title("RAG EPUB test")
    book.set_language("en")
    sections = []

    for section_number, text in enumerate(section_texts, start=1):
        item_id = f"section-{section_number}"
        content = f"<html><body><p>{text or ''}</p></body></html>"
        section = epub.EpubHtml(
            uid=item_id,
            file_name=f"{item_id}.xhtml",
            content=content,
        )
        book.add_item(section)
        sections.append(section)

    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.toc = tuple(
        epub.Link(section.file_name, section.id, section.id)
        for section, text in zip(sections, section_texts, strict=True)
        if text
    )
    book.spine = [(section.id, "yes") for section in sections]

    stream = io.BytesIO()
    epub.write_epub(stream, book)
    return stream.getvalue()


def _opendocument_bytes(mime_type: str, body_xml: str) -> bytes:
    xml_content = f"""<office:document-content
        xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
        xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
        xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0">
      <office:body>{body_xml}</office:body>
    </office:document-content>"""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("mimetype", mime_type, compress_type=zipfile.ZIP_STORED)
        archive.writestr("content.xml", xml_content)
    return stream.getvalue()


def _odt_bytes(paragraphs: tuple[str, ...]) -> bytes:
    paragraph_xml = "".join(f"<text:p>{escape(text)}</text:p>" for text in paragraphs)
    return _opendocument_bytes(
        "application/vnd.oasis.opendocument.text",
        f"<office:text>{paragraph_xml}</office:text>",
    )


def _odp_bytes(slide_texts: tuple[str | None, ...]) -> bytes:
    slide_xml = "".join(
        "<draw:page />"
        if text is None
        else (
            "<draw:page><draw:frame><draw:text-box><text:p>"
            f"{escape(text)}</text:p></draw:text-box></draw:frame></draw:page>"
        )
        for text in slide_texts
    )
    return _opendocument_bytes(
        "application/vnd.oasis.opendocument.presentation",
        f"<office:presentation>{slide_xml}</office:presentation>",
    )


class RagServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_query_embedding_runs_off_the_event_loop_thread(self) -> None:
        """Compute query embeddings outside the event-loop thread."""
        service = RagService()
        event_loop_thread = threading.get_ident()
        embedding_threads: list[int] = []

        def record_embedding_thread(query: str) -> list[float]:
            embedding_threads.append(threading.get_ident())
            return [0.1, 0.2]

        with (
            patch(
                "src.services.rag_service.embed_query",
                side_effect=record_embedding_thread,
            ),
            patch.object(
                service.repository,
                "hybrid_search",
                new_callable=AsyncMock,
                return_value=[],
            ) as hybrid_search,
        ):
            await service.search(org_id=17, query="  searchable question  ")

        self.assertEqual(len(embedding_threads), 1)
        self.assertNotEqual(embedding_threads[0], event_loop_thread)
        hybrid_search.assert_awaited_once_with(
            org_id=17,
            query="searchable question",
            query_embedding=[0.1, 0.2],
            limit=5,
        )

    async def test_query_embedding_failure_preserves_keyword_fallback(self) -> None:
        """Search with no vector when query embedding fails."""
        service = RagService()

        with (
            patch(
                "src.services.rag_service.embed_query",
                side_effect=RuntimeError("embedding unavailable"),
            ),
            patch.object(
                service.repository,
                "hybrid_search",
                new_callable=AsyncMock,
                return_value=[],
            ) as hybrid_search,
        ):
            await service.search(org_id=23, query="terms only", limit=3)

        hybrid_search.assert_awaited_once_with(
            org_id=23,
            query="terms only",
            query_embedding=None,
            limit=3,
        )

    async def test_blank_query_skips_embedding_and_repository(self) -> None:
        """Avoid retrieval and embedding work for blank queries."""
        service = RagService()

        with (
            patch("src.services.rag_service.embed_query") as embed,
            patch.object(
                service.repository, "hybrid_search", new_callable=AsyncMock
            ) as hybrid_search,
        ):
            results = await service.search(org_id=23, query=" \t ")

        self.assertEqual(results, [])
        embed.assert_not_called()
        hybrid_search.assert_not_awaited()

    async def test_indexes_docx_paragraphs_into_searchable_chunks(self) -> None:
        """Store merged DOCX text with IDs, counts, embeddings, and unknown pages."""
        service = RagService()
        document = RagDocumentDTO(
            rag_doc_id=12,
            org_id=7,
            file_name="notes.docx",
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            content=_docx_bytes(
                (
                    "First paragraph has enough words for indexing.",
                    "Second paragraph has enough words for indexing.",
                )
            ),
        )
        merged_content = (
            "First paragraph has enough words for indexing. "
            "Second paragraph has enough words for indexing."
        )
        embeddings = AsyncMock(return_value=[[0.25, 0.75]])

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_awaited_once_with([merged_content])
        insert_chunks.assert_awaited_once()
        chunks = insert_chunks.await_args.args[0]
        self.assertEqual(len(chunks), 1)
        chunk = chunks[0]
        self.assertEqual(chunk.rag_doc_id, 12)
        self.assertEqual(chunk.org_id, 7)
        self.assertEqual(chunk.page_ini, 0)
        self.assertEqual(chunk.page_end, 0)
        self.assertEqual(chunk.ordinal, 0)
        self.assertEqual(chunk.content, merged_content)
        self.assertEqual(chunk.word_count, 14)
        self.assertEqual(chunk.embedding, [0.25, 0.75])

    async def test_rejects_docx_without_eligible_content_before_indexing(self) -> None:
        """Reject missing, malformed, and textless DOCX without side effects."""
        invalid_contents = (
            None,
            b"not a DOCX archive",
            _docx_bytes(("short",)),
        )
        for content in invalid_contents:
            with self.subTest(content=content):
                service = RagService()
                document = RagDocumentDTO(
                    rag_doc_id=12,
                    org_id=7,
                    content_type=(
                        "application/vnd.openxmlformats-officedocument."
                        "wordprocessingml.document"
                    ),
                    content=content,
                )
                embeddings = AsyncMock()

                with (
                    patch("src.services.rag_service.embed_texts_async", embeddings),
                    patch.object(
                        service.repository,
                        "insert",
                        new_callable=AsyncMock,
                    ) as insert_chunks,
                    self.assertRaisesRegex(ValueError, "DOCX"),
                ):
                    await service.index_document(document)

                embeddings.assert_not_awaited()
                insert_chunks.assert_not_awaited()

    async def test_preserves_pdf_indexing_page_metadata(self) -> None:
        """Keep PDF extraction, page numbers, and chunk metadata unchanged."""
        service = RagService()
        text = "This is a PDF paragraph with enough text."
        document = RagDocumentDTO(
            rag_doc_id=21,
            org_id=8,
            content_type="application/pdf",
            content=_pdf_bytes(text),
        )
        embeddings = AsyncMock(return_value=[[0.5, 0.5]])

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_awaited_once_with([text])
        chunks = insert_chunks.await_args.args[0]
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].rag_doc_id, 21)
        self.assertEqual(chunks[0].org_id, 8)
        self.assertEqual(chunks[0].page_ini, 1)
        self.assertEqual(chunks[0].page_end, 1)
        self.assertEqual(chunks[0].content, text)
        self.assertEqual(chunks[0].word_count, 8)
        self.assertEqual(chunks[0].embedding, [0.5, 0.5])

    async def test_ignores_unsupported_content_types(self) -> None:
        """Keep unsupported content types as no-ops."""
        service = RagService()
        document = RagDocumentDTO(
            content_type="application/msword",
            content=b"unsupported legacy document",
        )
        embeddings = AsyncMock()

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_not_awaited()
        insert_chunks.assert_not_awaited()

    async def test_parses_docx_off_the_event_loop_thread(self) -> None:
        """Run synchronous DOCX parsing outside the event-loop thread."""
        service = RagService()
        document = RagDocumentDTO(
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
            content=_docx_bytes(("A sufficiently long paragraph for indexing.",)),
        )
        event_loop_thread = threading.get_ident()
        parser_threads: list[int] = []
        extract_paragraphs = rag_service_module.extract_docx_paragraphs

        def record_parser_thread(content: bytes) -> list[dict[str, int | str]]:
            parser_threads.append(threading.get_ident())
            return extract_paragraphs(content)

        with (
            patch(
                "src.services.rag_service.extract_docx_paragraphs",
                side_effect=record_parser_thread,
            ),
            patch("src.services.rag_service.embed_texts_async", new_callable=AsyncMock),
            patch.object(service.repository, "insert", new_callable=AsyncMock),
        ):
            await service.index_document(document)

        self.assertEqual(len(parser_threads), 1)
        self.assertNotEqual(parser_threads[0], event_loop_thread)

    async def test_indexes_each_nonempty_pptx_slide_separately(self) -> None:
        """Store one chunk per nonempty slide and retain total slide count."""
        service = RagService()
        first_text = "First slide contains searchable text."
        third_text = "Third slide text remains a separate chunk."
        document = RagDocumentDTO(
            rag_doc_id=31,
            org_id=9,
            file_name="presentation.pptx",
            content_type=(
                "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            ),
            content=_pptx_bytes((first_text, "tiny", None, third_text, None)),
        )
        embeddings = AsyncMock(return_value=[[0.1, 0.2], [0.5, 0.6], [0.3, 0.4]])

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_awaited_once_with([first_text, "tiny", third_text])
        insert_chunks.assert_awaited_once()
        self.assertEqual(insert_chunks.await_args.kwargs, {"page_count": 5})
        chunks = insert_chunks.await_args.args[0]
        self.assertEqual(len(chunks), 3)
        self.assertEqual(
            [
                (
                    chunk.rag_doc_id,
                    chunk.org_id,
                    chunk.page_ini,
                    chunk.page_end,
                    chunk.ordinal,
                    chunk.content,
                    chunk.word_count,
                    chunk.embedding,
                )
                for chunk in chunks
            ],
            [
                (31, 9, 1, 1, 0, first_text, 5, [0.1, 0.2]),
                (31, 9, 2, 2, 1, "tiny", 1, [0.5, 0.6]),
                (31, 9, 4, 4, 2, third_text, 7, [0.3, 0.4]),
            ],
        )

    async def test_rejects_pptx_without_text_before_indexing(self) -> None:
        """Reject invalid or textless presentations without side effects."""
        invalid_contents = (None, b"not a PPTX archive", _pptx_bytes((None, None)))
        for content in invalid_contents:
            with self.subTest(content=content):
                service = RagService()
                document = RagDocumentDTO(
                    rag_doc_id=31,
                    org_id=9,
                    content_type=(
                        "application/vnd.openxmlformats-officedocument."
                        "presentationml.presentation"
                    ),
                    content=content,
                )
                embeddings = AsyncMock()

                with (
                    patch("src.services.rag_service.embed_texts_async", embeddings),
                    patch.object(
                        service.repository,
                        "insert",
                        new_callable=AsyncMock,
                    ) as insert_chunks,
                    self.assertRaisesRegex(ValueError, "PPTX"),
                ):
                    await service.index_document(document)

                embeddings.assert_not_awaited()
                insert_chunks.assert_not_awaited()

    async def test_parses_pptx_off_the_event_loop_thread(self) -> None:
        """Run synchronous PPTX parsing outside the event-loop thread."""
        service = RagService()
        document = RagDocumentDTO(
            content_type=(
                "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            ),
            content=_pptx_bytes(("A slide with enough text to index.",)),
        )
        event_loop_thread = threading.get_ident()
        parser_threads: list[int] = []
        extract_slides = rag_service_module.extract_pptx_slides

        def record_parser_thread(
            content: bytes,
        ) -> tuple[int, list[dict[str, int | str]]]:
            parser_threads.append(threading.get_ident())
            return extract_slides(content)

        with (
            patch(
                "src.services.rag_service.extract_pptx_slides",
                side_effect=record_parser_thread,
            ),
            patch("src.services.rag_service.embed_texts_async", new_callable=AsyncMock),
            patch.object(service.repository, "insert", new_callable=AsyncMock),
        ):
            await service.index_document(document)

        self.assertEqual(len(parser_threads), 1)
        self.assertNotEqual(parser_threads[0], event_loop_thread)

    async def test_indexes_each_nonempty_epub_section_separately(self) -> None:
        """Store separate chunks with spine positions and complete section count."""
        service = RagService()
        first_text = "First section can be indexed."
        fourth_text = "Fourth section stays separate."
        document = RagDocumentDTO(
            rag_doc_id=41,
            org_id=11,
            file_name="book.epub",
            content_type="application/epub+zip",
            content=_epub_bytes((first_text, None, "tiny", fourth_text)),
        )
        embeddings = AsyncMock(return_value=[[0.1, 0.2], [0.5, 0.6], [0.3, 0.4]])

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_awaited_once_with([first_text, "tiny", fourth_text])
        insert_chunks.assert_awaited_once()
        self.assertEqual(insert_chunks.await_args.kwargs, {"page_count": 4})
        chunks = insert_chunks.await_args.args[0]
        self.assertEqual(
            [
                (
                    chunk.rag_doc_id,
                    chunk.org_id,
                    chunk.page_ini,
                    chunk.page_end,
                    chunk.ordinal,
                    chunk.content,
                    chunk.word_count,
                    chunk.embedding,
                )
                for chunk in chunks
            ],
            [
                (41, 11, 1, 1, 0, first_text, 5, [0.1, 0.2]),
                (41, 11, 3, 3, 1, "tiny", 1, [0.5, 0.6]),
                (41, 11, 4, 4, 2, fourth_text, 4, [0.3, 0.4]),
            ],
        )

    async def test_rejects_epub_without_text_before_indexing(self) -> None:
        """Reject missing, malformed, and textless EPUBs without side effects."""
        invalid_contents = (None, b"not an EPUB archive", _epub_bytes((None, None)))
        for content in invalid_contents:
            with self.subTest(content=content):
                service = RagService()
                document = RagDocumentDTO(
                    rag_doc_id=41,
                    org_id=11,
                    content_type="application/epub+zip",
                    content=content,
                )
                embeddings = AsyncMock()

                with (
                    patch("src.services.rag_service.embed_texts_async", embeddings),
                    patch.object(
                        service.repository,
                        "insert",
                        new_callable=AsyncMock,
                    ) as insert_chunks,
                    self.assertRaisesRegex(ValueError, "EPUB"),
                ):
                    await service.index_document(document)

                embeddings.assert_not_awaited()
                insert_chunks.assert_not_awaited()

    async def test_parses_epub_off_the_event_loop_thread(self) -> None:
        """Run synchronous EPUB parsing outside the event-loop thread."""
        service = RagService()
        document = RagDocumentDTO(
            content_type="application/epub+zip",
            content=_epub_bytes(("A readable EPUB section.",)),
        )
        event_loop_thread = threading.get_ident()
        parser_threads: list[int] = []
        extract_sections = rag_service_module.extract_epub_sections

        def record_parser_thread(
            content: bytes,
        ) -> tuple[int, list[dict[str, int | str]]]:
            parser_threads.append(threading.get_ident())
            return extract_sections(content)

        with (
            patch(
                "src.services.rag_service.extract_epub_sections",
                side_effect=record_parser_thread,
            ),
            patch("src.services.rag_service.embed_texts_async", new_callable=AsyncMock),
            patch.object(service.repository, "insert", new_callable=AsyncMock),
        ):
            await service.index_document(document)

        self.assertEqual(len(parser_threads), 1)
        self.assertNotEqual(parser_threads[0], event_loop_thread)

    async def test_indexes_odt_paragraphs_with_unknown_page_metadata(self) -> None:
        """Store normalized Writer paragraphs through the shared chunk flow."""
        service = RagService()
        paragraph = "Writer paragraphs use the shared indexing workflow."
        document = RagDocumentDTO(
            rag_doc_id=51,
            org_id=13,
            file_name="writer.odt",
            content_type="application/vnd.oasis.opendocument.text",
            content=_odt_bytes((paragraph,)),
        )
        embeddings = AsyncMock(return_value=[[0.4, 0.6]])

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_awaited_once_with([paragraph])
        insert_chunks.assert_awaited_once()
        self.assertEqual(insert_chunks.await_args.kwargs, {})
        (chunk,) = insert_chunks.await_args.args[0]
        self.assertEqual(
            (
                chunk.rag_doc_id,
                chunk.org_id,
                chunk.page_ini,
                chunk.page_end,
                chunk.ordinal,
                chunk.content,
                chunk.word_count,
                chunk.embedding,
            ),
            (51, 13, 0, 0, 0, paragraph, 7, [0.4, 0.6]),
        )

    async def test_rejects_odt_without_eligible_paragraphs_before_indexing(
        self,
    ) -> None:
        """Reject invalid or ineligible Writer content without side effects."""
        invalid_contents = (None, b"not an ODT archive", _odt_bytes(("short",)))
        for content in invalid_contents:
            with self.subTest(content=content):
                service = RagService()
                document = RagDocumentDTO(
                    content_type="application/vnd.oasis.opendocument.text",
                    content=content,
                )
                embeddings = AsyncMock()

                with (
                    patch("src.services.rag_service.embed_texts_async", embeddings),
                    patch.object(
                        service.repository,
                        "insert",
                        new_callable=AsyncMock,
                    ) as insert_chunks,
                    self.assertRaisesRegex(ValueError, "ODT"),
                ):
                    await service.index_document(document)

                embeddings.assert_not_awaited()
                insert_chunks.assert_not_awaited()

    async def test_parses_odt_off_the_event_loop_thread(self) -> None:
        """Run synchronous Writer parsing outside the event-loop thread."""
        service = RagService()
        document = RagDocumentDTO(
            content_type="application/vnd.oasis.opendocument.text",
            content=_odt_bytes(("A Writer paragraph containing enough text.",)),
        )
        event_loop_thread = threading.get_ident()
        parser_threads: list[int] = []
        extract_paragraphs = rag_service_module.extract_odt_paragraphs

        def record_parser_thread(content: bytes) -> list[dict[str, int | str]]:
            parser_threads.append(threading.get_ident())
            return extract_paragraphs(content)

        with (
            patch(
                "src.services.rag_service.extract_odt_paragraphs",
                side_effect=record_parser_thread,
            ),
            patch("src.services.rag_service.embed_texts_async", new_callable=AsyncMock),
            patch.object(service.repository, "insert", new_callable=AsyncMock),
        ):
            await service.index_document(document)

        self.assertEqual(len(parser_threads), 1)
        self.assertNotEqual(parser_threads[0], event_loop_thread)

    async def test_indexes_odp_slides_separately_with_complete_slide_count(
        self,
    ) -> None:
        """Store separate Impress slide chunks and preserve blank slide positions."""
        service = RagService()
        first_text = "First Impress slide text."
        third_text = "Third slide text retains its position."
        document = RagDocumentDTO(
            rag_doc_id=52,
            org_id=14,
            file_name="presentation.odp",
            content_type="application/vnd.oasis.opendocument.presentation",
            content=_odp_bytes((first_text, None, third_text, None)),
        )
        embeddings = AsyncMock(return_value=[[0.1, 0.2], [0.3, 0.4]])

        with (
            patch("src.services.rag_service.embed_texts_async", embeddings),
            patch.object(
                service.repository, "insert", new_callable=AsyncMock
            ) as insert_chunks,
        ):
            await service.index_document(document)

        embeddings.assert_awaited_once_with([first_text, third_text])
        insert_chunks.assert_awaited_once()
        self.assertEqual(insert_chunks.await_args.kwargs, {"page_count": 4})
        chunks = insert_chunks.await_args.args[0]
        self.assertEqual(
            [
                (
                    chunk.rag_doc_id,
                    chunk.org_id,
                    chunk.page_ini,
                    chunk.page_end,
                    chunk.ordinal,
                    chunk.content,
                    chunk.word_count,
                    chunk.embedding,
                )
                for chunk in chunks
            ],
            [
                (52, 14, 1, 1, 0, first_text, 4, [0.1, 0.2]),
                (52, 14, 3, 3, 1, third_text, 6, [0.3, 0.4]),
            ],
        )

    async def test_rejects_odp_without_slide_text_before_indexing(self) -> None:
        """Reject invalid or textless Impress content without side effects."""
        invalid_contents = (None, b"not an ODP archive", _odp_bytes((None, None)))
        for content in invalid_contents:
            with self.subTest(content=content):
                service = RagService()
                document = RagDocumentDTO(
                    content_type="application/vnd.oasis.opendocument.presentation",
                    content=content,
                )
                embeddings = AsyncMock()

                with (
                    patch("src.services.rag_service.embed_texts_async", embeddings),
                    patch.object(
                        service.repository,
                        "insert",
                        new_callable=AsyncMock,
                    ) as insert_chunks,
                    self.assertRaisesRegex(ValueError, "ODP"),
                ):
                    await service.index_document(document)

                embeddings.assert_not_awaited()
                insert_chunks.assert_not_awaited()

    async def test_parses_odp_off_the_event_loop_thread(self) -> None:
        """Run synchronous Impress parsing outside the event-loop thread."""
        service = RagService()
        document = RagDocumentDTO(
            content_type="application/vnd.oasis.opendocument.presentation",
            content=_odp_bytes(("An Impress slide with enough text.",)),
        )
        event_loop_thread = threading.get_ident()
        parser_threads: list[int] = []
        extract_slides = rag_service_module.extract_odp_slides

        def record_parser_thread(
            content: bytes,
        ) -> tuple[int, list[dict[str, int | str]]]:
            parser_threads.append(threading.get_ident())
            return extract_slides(content)

        with (
            patch(
                "src.services.rag_service.extract_odp_slides",
                side_effect=record_parser_thread,
            ),
            patch("src.services.rag_service.embed_texts_async", new_callable=AsyncMock),
            patch.object(service.repository, "insert", new_callable=AsyncMock),
        ):
            await service.index_document(document)

        self.assertEqual(len(parser_threads), 1)
        self.assertNotEqual(parser_threads[0], event_loop_thread)


if __name__ == "__main__":
    unittest.main()
