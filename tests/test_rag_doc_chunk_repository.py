import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.dtos.rag_doc_chunk import RagDocumentChunkDTO
from src.repositories.postgres.rag_doc_chunk import RagDocumentChunkRepository


def _chunk(ordinal: int, page_end: int) -> RagDocumentChunkDTO:
    return RagDocumentChunkDTO(
        rag_chunk_id=0,
        rag_doc_id=42,
        org_id=9,
        page_ini=page_end,
        page_end=page_end,
        ordinal=ordinal,
        content=f"Slide {page_end} content",
        word_count=3,
        embedding=[0.1, 0.2],
    )


def _connection(cursor: MagicMock) -> MagicMock:
    cursor_context = MagicMock()
    cursor_context.__aenter__ = AsyncMock(return_value=cursor)
    cursor_context.__aexit__ = AsyncMock(return_value=None)

    connection = MagicMock()
    connection.cursor.return_value = cursor_context
    connection.commit = AsyncMock()
    connection.close = AsyncMock()
    return connection


class RagDocumentChunkRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_uses_explicit_presentation_slide_count(self) -> None:
        """Store the supplied total slide count even when trailing slides are blank."""
        repository = RagDocumentChunkRepository()
        cursor = MagicMock()
        cursor.execute = AsyncMock()
        cursor.fetchone = AsyncMock(return_value={"rag_chunk_id": 100})
        connection = _connection(cursor)

        with (
            patch.object(
                repository,
                "connect",
                new_callable=AsyncMock,
                side_effect=[connection] * 2,
            ),
            patch(
                "src.repositories.postgres.rag_doc_chunk.get_user_name",
                return_value="test",
            ),
        ):
            inserted_ids = await repository.insert([_chunk(0, 3)], page_count=5)

        self.assertEqual(inserted_ids, [100])
        self.assertEqual(cursor.execute.await_args_list[-1].args[1], (1, 5, 42))
        self.assertEqual(connection.commit.await_count, 2)
        connection.close.assert_not_awaited()

    async def test_defaults_page_count_to_maximum_chunk_page(self) -> None:
        """Keep the existing maximum chunk page behavior when no override is given."""
        repository = RagDocumentChunkRepository()
        cursor = MagicMock()
        cursor.execute = AsyncMock()
        cursor.fetchone = AsyncMock(
            side_effect=[{"rag_chunk_id": 100}, {"rag_chunk_id": 101}]
        )
        connection = _connection(cursor)

        with (
            patch.object(
                repository,
                "connect",
                new_callable=AsyncMock,
                side_effect=[connection] * 2,
            ),
            patch(
                "src.repositories.postgres.rag_doc_chunk.get_user_name",
                return_value="test",
            ),
        ):
            await repository.insert([_chunk(0, 2), _chunk(1, 4)])

        self.assertEqual(cursor.execute.await_args_list[-1].args[1], (2, 4, 42))


if __name__ == "__main__":
    unittest.main()
