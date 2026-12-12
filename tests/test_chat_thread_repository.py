import unittest
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

from psycopg.types.json import Jsonb

from src.dtos.chat_thread import ChatThreadDTO
from src.repositories.postgres.chat_thread import ChatThreadRepository


class FakeCursor:
    def __init__(
        self,
        rows: list[dict[str, Any]] | None = None,
        inserted_id: int = 0,
        rowcount: int = 0,
    ) -> None:
        """Create a cursor that records SQL and simulates PostgreSQL results.

        Args:
            rows: Rows returned by select statements.
            inserted_id: ID returned by simulated insert statements.
            rowcount: Number of rows affected by a simulated statement.
        """
        self.rows = rows or []
        self.inserted_id = inserted_id
        self.rowcount = rowcount
        self.calls: list[tuple[str, Any]] = []
        self.fetchone_result: dict[str, int] | None = None

    async def __aenter__(self) -> FakeCursor:
        """Enter the asynchronous cursor context manager.

        Returns:
            This cursor.
        """
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Exit the asynchronous cursor context manager.

        Args:
            args: Exception information supplied by the context manager.
        """
        return None

    async def execute(self, query: str, params: Any = None) -> FakeCursor:
        """Record an SQL statement and simulate an inserted ID.

        Args:
            query: SQL statement to execute.
            params: Values bound to the SQL statement.

        Returns:
            This cursor.
        """
        recorded_params = params.copy() if isinstance(params, dict) else params
        self.calls.append((query, recorded_params))
        if query.lstrip().startswith("INSERT"):
            self.fetchone_result = {"chat_id": self.inserted_id}
        return self

    async def fetchall(self) -> list[dict[str, Any]]:
        """Return the rows configured for this cursor."""
        return self.rows

    async def fetchone(self) -> dict[str, int] | None:
        """Return the simulated insert result."""
        return self.fetchone_result


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        """Create a connection that provides the supplied cursor.

        Args:
            cursor: Cursor instance used for all connection operations.
        """
        self.closed = False
        self.cursor_instance = cursor
        self.commit_calls = 0

    def cursor(self) -> FakeCursor:
        """Return the connection's cursor."""
        return self.cursor_instance

    async def commit(self) -> None:
        """Count a simulated transaction commit."""
        self.commit_calls += 1


class ChatThreadDTOTests(unittest.TestCase):
    def test_round_trips_json_content_and_timestamps(self) -> None:
        """Preserve JSON content and audit timestamps when mapping a row."""
        timestamp = datetime(2026, 11, 21, 14, 50, tzinfo=UTC)
        thread = ChatThreadDTO(
            chat_id=4,
            user_id=2,
            title="A conversation",
            content=[{"role": "user", "content": "Hello"}],
            created_on=timestamp,
            created_by="creator",
            updated_on=timestamp,
            updated_by="editor",
        )

        mapped = ChatThreadDTO.from_dict(thread.to_dict())

        self.assertEqual(mapped, thread)
        self.assertEqual(mapped.content, [{"role": "user", "content": "Hello"}])
        self.assertEqual(mapped.created_on, timestamp)
        self.assertEqual(mapped.updated_on, timestamp)

    def test_defaults_match_table_defaults_and_nullable_content(self) -> None:
        """Use table defaults for a new thread and allow absent JSON content."""
        thread = ChatThreadDTO(user_id=3)

        self.assertEqual(thread.chat_id, 0)
        self.assertEqual(thread.title, "")
        self.assertIsNone(thread.content)
        self.assertEqual(thread.created_by, "admin")
        self.assertEqual(thread.updated_by, "admin")
        self.assertIsNotNone(thread.created_on.utcoffset())
        self.assertIsNotNone(thread.updated_on.utcoffset())


class ChatThreadRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def create_repository(
        self, cursor: FakeCursor
    ) -> tuple[ChatThreadRepository, FakeConnection]:
        """Create a repository wired to an in-memory async connection."""
        repository = ChatThreadRepository()
        connection = FakeConnection(cursor)
        repository.conn = connection  # type: ignore[assignment]
        repository.connect = AsyncMock(return_value=connection)  # type: ignore[method-assign]
        return repository, connection

    def make_thread(self, chat_id: int = 0) -> ChatThreadDTO:
        """Create a thread with representative values for repository tests."""
        return ChatThreadDTO(
            chat_id=chat_id,
            user_id=3,
            title="A conversation",
            content=[{"role": "assistant", "content": "Hello"}],
            created_by="creator",
            updated_by="editor",
        )

    async def test_list_filters_by_user_and_omits_json_content(self) -> None:
        """List a user's threads without fetching their message history."""
        thread = self.make_thread(chat_id=8)
        row = thread.to_dict()
        row.pop("content")
        cursor = FakeCursor(rows=[row])
        repository, _ = self.create_repository(cursor)

        result = await repository.list(user_id=3)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].chat_id, 8)
        self.assertEqual(result[0].user_id, 3)
        self.assertIsNone(result[0].content)
        query, params = cursor.calls[0]
        normalized_query = " ".join(query.split())
        self.assertIn("FROM public.chat_thread", normalized_query)
        self.assertIn("WHERE user_id = %s", normalized_query)
        self.assertIn("ORDER BY updated_on DESC", normalized_query)
        self.assertNotIn("content", normalized_query)
        self.assertEqual(params, (3,))

    async def test_list_returns_empty_list_when_user_has_no_threads(self) -> None:
        """Return an empty list when a user has no chat threads."""
        repository, _ = self.create_repository(FakeCursor())

        self.assertEqual(await repository.list(user_id=3), [])

    async def test_load_returns_thread_scoped_to_user(self) -> None:
        """Load a thread by ID and owner, including its JSON content."""
        thread = self.make_thread(chat_id=8)
        cursor = FakeCursor(rows=[thread.to_dict()])
        repository, _ = self.create_repository(cursor)

        result = await repository.load(chat_id=8, user_id=3)

        self.assertEqual(result, thread)
        query, params = cursor.calls[0]
        normalized_query = " ".join(query.split())
        self.assertIn("WHERE chat_id = %s", normalized_query)
        self.assertIn("AND user_id = %s", normalized_query)
        self.assertIn("content", normalized_query)
        self.assertEqual(params, (8, 3))

    async def test_load_returns_none_when_thread_is_missing_or_not_owned(self) -> None:
        """Return None when no thread matches both the ID and owner."""
        repository, _ = self.create_repository(FakeCursor())

        self.assertIsNone(await repository.load(chat_id=99, user_id=3))

    async def test_save_inserts_thread_and_returns_generated_id(self) -> None:
        """Insert a thread, adapt JSON content, and return its generated ID."""
        thread = self.make_thread()
        cursor = FakeCursor(inserted_id=12)
        repository, connection = self.create_repository(cursor)

        result = await repository.save(thread)

        self.assertEqual(result["chat_id"], 12)
        self.assertEqual(result["content"], thread.content)
        query, params = cursor.calls[0]
        self.assertEqual(
            query.lstrip().split()[:3], ["INSERT", "INTO", "public.chat_thread"]
        )
        self.assertIn("RETURNING chat_id", query)
        self.assertNotIn("chat_id", query.split("VALUES", maxsplit=1)[0])
        self.assertIsInstance(params["content"], Jsonb)
        self.assertEqual(params["content"].obj, thread.content)
        self.assertEqual(params["created_on"], thread.created_on)
        self.assertEqual(params["created_by"], "creator")
        self.assertEqual(params["updated_on"], thread.updated_on)
        self.assertEqual(params["updated_by"], "editor")
        self.assertEqual(connection.commit_calls, 1)

    async def test_save_updates_existing_thread_for_its_owner(self) -> None:
        """Update a thread using its ID and owner without changing creation data."""
        thread = self.make_thread(chat_id=12)
        cursor = FakeCursor()
        repository, connection = self.create_repository(cursor)

        result = await repository.save(thread)

        self.assertEqual(result["chat_id"], 12)
        self.assertEqual(result["content"], thread.content)
        query, params = cursor.calls[0]
        normalized_query = " ".join(query.split())
        self.assertIn("UPDATE public.chat_thread", normalized_query)
        self.assertIn("WHERE chat_id = %(chat_id)s", normalized_query)
        self.assertIn("AND user_id = %(user_id)s", normalized_query)
        self.assertIn("updated_on = %(updated_on)s", normalized_query)
        self.assertNotIn("created_on =", normalized_query)
        self.assertNotIn("created_by =", normalized_query)
        self.assertIsInstance(params["content"], Jsonb)
        self.assertEqual(params["user_id"], 3)
        self.assertEqual(connection.commit_calls, 1)

    async def test_delete_is_scoped_to_thread_and_owner(self) -> None:
        """Delete only a matching chat thread owned by the requested user."""
        cursor = FakeCursor(rowcount=1)
        repository, connection = self.create_repository(cursor)

        result = await repository.delete(chat_id=12, user_id=3)

        self.assertTrue(result)
        query, params = cursor.calls[0]
        normalized_query = " ".join(query.split())
        self.assertEqual(
            normalized_query.split()[:3], ["DELETE", "FROM", "public.chat_thread"]
        )
        self.assertIn("WHERE chat_id = %s", normalized_query)
        self.assertIn("AND user_id = %s", normalized_query)
        self.assertEqual(params, (12, 3))
        self.assertEqual(connection.commit_calls, 1)

    async def test_delete_returns_false_when_thread_is_missing_or_not_owned(
        self,
    ) -> None:
        """Return False when no thread matches both the ID and owner."""
        cursor = FakeCursor(rowcount=0)
        repository, _ = self.create_repository(cursor)

        self.assertFalse(await repository.delete(chat_id=99, user_id=3))


if __name__ == "__main__":
    unittest.main()
