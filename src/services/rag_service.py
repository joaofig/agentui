import asyncio

import pymupdf
from beartype import beartype
from loguru import logger

from src.dtos.rag_doc_chunk import RagDocumentChunkDTO
from src.dtos.rag_document import RagDocumentDTO
from src.dtos.search_hit import SearchHit
from src.repositories.postgres.rag_doc_chunk import RagDocumentChunkRepository
from src.repositories.postgres.rag_document import RagDocumentRepository
from src.services.docx import extract_docx_paragraphs
from src.services.embeddings import embed_texts_async
from src.services.epub import extract_epub_sections
from src.services.markdown import extract_markdown_chunks
from src.services.opendocument import extract_odp_slides, extract_odt_paragraphs
from src.services.pdf import extract_pdf_paragraphs
from src.services.pptx import extract_pptx_slides
from src.services.text import count_words


@beartype
def merge_chunks(
    chunks: list[RagDocumentChunkDTO], min_words: int = 100
) -> list[RagDocumentChunkDTO]:
    result: list[RagDocumentChunkDTO] = []

    chunk = chunks[0]
    for next_chunk in chunks[1:]:
        chunk = chunk.merge(next_chunk)
        if chunk.word_count > min_words:
            result.append(chunk)
            chunk = next_chunk
    result.append(chunk)
    return result


class RagService:
    """High-level service providing RAG operations against PostgreSQL knowledge base."""

    def __init__(self) -> None:
        self.repository = RagDocumentChunkRepository()

    async def _index_paragraphs(
        self,
        document: RagDocumentDTO,
        paragraphs: list[dict[str, int | str]],
        file_format: str,
    ) -> None:
        """Build, embed, and store chunks for extracted document paragraphs."""
        small_chunks = [
            RagDocumentChunkDTO(
                rag_chunk_id=0,
                rag_doc_id=document.rag_doc_id,
                org_id=document.org_id,
                page_ini=int(paragraph.get("page", 0)),
                page_end=int(paragraph.get("page", 0)),
                ordinal=ordinal,
                content=str(paragraph.get("text", "")),
                word_count=count_words(str(paragraph.get("text", ""))),
                embedding=None,
            )
            for ordinal, paragraph in enumerate(paragraphs)
        ]
        logger.info(f"Extracted {len(small_chunks)} small chunks from {file_format}")

        chunks = merge_chunks(small_chunks)
        logger.info(
            f"Merged {len(small_chunks)} small chunks into {len(chunks)} large chunks"
        )

        await self._embed_and_insert_chunks(chunks)

    async def _embed_and_insert_chunks(
        self,
        chunks: list[RagDocumentChunkDTO],
        page_count: int | None = None,
    ) -> None:
        """Embed and persist already prepared document chunks."""
        content_list = [str(chunk.content) for chunk in chunks]
        embedding_list = await embed_texts_async(content_list)

        for chunk, embedding in zip(chunks, embedding_list, strict=False):
            chunk.embedding = embedding

        if page_count is None:
            ids = await self.repository.insert(chunks)
        else:
            ids = await self.repository.insert(chunks, page_count=page_count)
        logger.info(f"Inserted {len(ids)} chunks")

    async def _index_pdf(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("PDF document content is missing.")

        doc: pymupdf.PdfDocument = pymupdf.open(stream=document.content, filetype="pdf")
        paragraphs = extract_pdf_paragraphs(doc)
        await self._index_paragraphs(document, paragraphs, "PDF")

    async def _index_markdown(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("Markdown document content is missing.")

        try:
            markdown_chunks = await asyncio.to_thread(
                extract_markdown_chunks, document.content
            )
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalize Markdown parser failures
            raise ValueError(
                "Markdown document content is invalid or unreadable."
            ) from exc

        chunks = [
            RagDocumentChunkDTO(
                rag_chunk_id=0,
                rag_doc_id=document.rag_doc_id,
                org_id=document.org_id,
                page_ini=0,
                page_end=0,
                ordinal=ordinal,
                content=content,
                word_count=count_words(content),
                embedding=None,
            )
            for ordinal, content in enumerate(markdown_chunks)
        ]
        await self._embed_and_insert_chunks(chunks)

    async def _index_docx(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("DOCX document content is missing.")

        try:
            paragraphs = await asyncio.to_thread(
                extract_docx_paragraphs, document.content
            )
        except Exception as exc:  # noqa: BLE001 - normalize DOCX parser failures
            raise ValueError("DOCX document content is invalid or unreadable.") from exc

        if not paragraphs:
            raise ValueError("DOCX document contains no eligible paragraphs.")

        await self._index_paragraphs(document, paragraphs, "DOCX")

    async def _index_pptx(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("PPTX document content is missing.")

        try:
            slide_count, slides = await asyncio.to_thread(
                extract_pptx_slides, document.content
            )
        except Exception as exc:  # noqa: BLE001 - normalize PPTX parser failures
            raise ValueError("PPTX document content is invalid or unreadable.") from exc

        if not slides:
            raise ValueError("PPTX document contains no extractable slide text.")

        chunks = [
            RagDocumentChunkDTO(
                rag_chunk_id=0,
                rag_doc_id=document.rag_doc_id,
                org_id=document.org_id,
                page_ini=int(slide["page"]),
                page_end=int(slide["page"]),
                ordinal=ordinal,
                content=str(slide["text"]),
                word_count=count_words(str(slide["text"])),
                embedding=None,
            )
            for ordinal, slide in enumerate(slides)
        ]
        logger.info(f"Extracted {len(chunks)} slide chunks from PPTX")
        await self._embed_and_insert_chunks(chunks, page_count=slide_count)

    async def _index_epub(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("EPUB document content is missing.")

        try:
            section_count, sections = await asyncio.to_thread(
                extract_epub_sections, document.content
            )
        except Exception as exc:  # noqa: BLE001 - normalize EPUB parser failures
            raise ValueError("EPUB document content is invalid or unreadable.") from exc

        if not sections:
            raise ValueError(
                "EPUB document contains no extractable spine section text."
            )

        chunks = [
            RagDocumentChunkDTO(
                rag_chunk_id=0,
                rag_doc_id=document.rag_doc_id,
                org_id=document.org_id,
                page_ini=int(section["page"]),
                page_end=int(section["page"]),
                ordinal=ordinal,
                content=str(section["text"]),
                word_count=count_words(str(section["text"])),
                embedding=None,
            )
            for ordinal, section in enumerate(sections)
        ]
        logger.info(f"Extracted {len(chunks)} spine section chunks from EPUB")
        await self._embed_and_insert_chunks(chunks, page_count=section_count)

    async def _index_odt(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("ODT document content is missing.")

        try:
            paragraphs = await asyncio.to_thread(
                extract_odt_paragraphs, document.content
            )
        except Exception as exc:  # noqa: BLE001 - normalize ODT parser failures
            raise ValueError("ODT document content is invalid or unreadable.") from exc

        if not paragraphs:
            raise ValueError("ODT document contains no eligible paragraphs.")

        await self._index_paragraphs(document, paragraphs, "ODT")

    async def _index_odp(self, document: RagDocumentDTO) -> None:
        if document.content is None:
            raise ValueError("ODP document content is missing.")

        try:
            slide_count, slides = await asyncio.to_thread(
                extract_odp_slides, document.content
            )
        except Exception as exc:  # noqa: BLE001 - normalize ODP parser failures
            raise ValueError("ODP document content is invalid or unreadable.") from exc

        if not slides:
            raise ValueError("ODP document contains no extractable slide text.")

        chunks = [
            RagDocumentChunkDTO(
                rag_chunk_id=0,
                rag_doc_id=document.rag_doc_id,
                org_id=document.org_id,
                page_ini=int(slide["page"]),
                page_end=int(slide["page"]),
                ordinal=ordinal,
                content=str(slide["text"]),
                word_count=count_words(str(slide["text"])),
                embedding=None,
            )
            for ordinal, slide in enumerate(slides)
        ]
        logger.info(f"Extracted {len(chunks)} slide chunks from ODP")
        await self._embed_and_insert_chunks(chunks, page_count=slide_count)

    async def index_document(self, document: RagDocumentDTO) -> None:
        """Index supported PDF, Markdown, DOCX, PPTX, EPUB, ODT, or ODP content.

        Args:
            document: Document metadata and file content to index.

        Raises:
            ValueError: If a Markdown, DOCX, PPTX, EPUB, ODT, or ODP input is
                missing, invalid, or contains no eligible text.
        """
        match document.content_type:
            case "application/pdf":
                await self._index_pdf(document)
            case "text/markdown":
                await self._index_markdown(document)
            case (
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ):
                await self._index_docx(document)
            case (
                "application/vnd.openxmlformats-officedocument."
                "presentationml.presentation"
            ):
                await self._index_pptx(document)
            case "application/epub+zip":
                await self._index_epub(document)
            case "application/vnd.oasis.opendocument.text":
                await self._index_odt(document)
            case "application/vnd.oasis.opendocument.presentation":
                await self._index_odp(document)

    @beartype
    async def search(self, org_id: int, query: str, limit: int = 5) -> list[SearchHit]:
        """Perform hybrid search with fallback to keyword search."""
        logger.info(f"Searching for '{query}'")
        if not query or not query.strip():
            return []

        cleaned_query = query.strip()
        query_embedding: list[float] | None = None

        try:
            embeddings = await embed_texts_async([cleaned_query])
            query_embedding = embeddings[0] if embeddings else None
        except Exception as exc:  # noqa: BLE001 - degrade gracefully to keyword search
            logger.warning(
                f"Failed to generate embedding for query '{cleaned_query}': {exc}. "
                "Falling back to keyword search."
            )

        return await self.repository.hybrid_search(
            org_id=org_id,
            query=cleaned_query,
            query_embedding=query_embedding,
            limit=limit,
        )

    @beartype
    def search_and_format(self, org_id: int, query: str, limit: int = 5) -> str:
        """Search the knowledge base and format findings as structured LLM context."""
        logger.info(f"Searching knowledge base for query: '{query}'")
        hits = asyncio.run(self.search(org_id, query, limit=limit))
        if not hits:
            return (
                "No relevant documents found in the knowledge base for "
                f"query: '{query}'."
            )

        formatted_results = [
            f"Found {len(hits)} relevant passage(s) in PostgreSQL Knowledge Base:\n"
        ]
        for i, hit in enumerate(hits, start=1):
            source_info = (
                f"Document #{hit.document_id}: '{hit.title or hit.file_name}' "
                f"(File: {hit.file_name}, Pages: {hit.page_ini}/{hit.page_end})"
            )
            formatted_results.append(
                f"[{i}] {source_info}\n"
                f"Relevance Score: {hit.score:.4f} (Type: {hit.search_type})\n"
                f"Content:\n{hit.content.strip()}\n"
            )

        return "\n---\n".join(formatted_results)

    @beartype
    async def get_document_details_formatted(self, document_id: int) -> str:
        """Retrieve and format all chunks of a document."""
        chunks = await self.repository.list(document_id)
        if not chunks:
            return f"No chunks found for Document ID {document_id}."

        lines = [f"Document ID {document_id} Chunks ({len(chunks)}):"]
        for c in chunks:
            lines.append(
                f"\n[Pages {c.page_ini}/{c.page_end}, Chunk #{c.ordinal}]:\n"
                f"{c.content.strip()}"
            )
        return "\n".join(lines)

    @beartype
    async def list_documents_formatted(self, org_id: int, limit: int = 50) -> str:
        """Format the list of indexed documents in the database."""
        repository = RagDocumentRepository()
        docs = await repository.list(org_id)
        if len(docs) == 0:
            logger.info(
                "No documents are currently indexed in the PostgreSQL knowledge base."
            )
            return (
                "No documents are currently indexed in the PostgreSQL knowledge base."
            )
        docs = docs[:limit]

        lines = [f"Indexed Documents ({len(docs)}):"]
        for d in docs:
            lines.append(
                f"- ID: {d.rag_doc_id} | Title: '{d.title}' | File: '{d.file_name}' | "
                f"Pages: {d.page_count} | Chunks: {d.chunk_count} | Status: {d.status}"
            )
        result = "\n".join(lines)
        logger.info(result)
        return result
