import io
import threading
import unittest
from unittest.mock import AsyncMock, patch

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


class RagServiceTests(unittest.IsolatedAsyncioTestCase):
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


if __name__ == "__main__":
    unittest.main()
