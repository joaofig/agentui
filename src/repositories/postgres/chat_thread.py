from typing import Any, LiteralString, cast, List

from psycopg.types.json import Jsonb

from dtos.chat_thread import ChatThreadDTO
from repositories.postgres.base import PostgresRepositoryAsync


class ChatThreadRepository(PostgresRepositoryAsync):
    """PostgreSQL repository for `chat_thread` records."""

    async def list(self, user_id: int) -> List[ChatThreadDTO]:
        """List a user's chat threads without loading their message content.

        Args:
            user_id: ID of the user whose threads should be returned.

        Returns:
            The user's threads ordered by most recently updated first.
        """
        sql: LiteralString = """
            SELECT  chat_id, user_id, title, created_on, created_by,
                    updated_on, updated_by
            FROM    public.chat_thread
            WHERE   user_id = %s
            ORDER BY updated_on DESC
        """
        result = await self.execute_query(sql, (user_id,))
        return [
            ChatThreadDTO.from_dict(cast(dict[str, Any], row))
            for row in result
        ]

    async def load(self, chat_id: int, user_id: int) -> ChatThreadDTO | None:
        """Load a chat thread by its ID and owning user.

        Args:
            chat_id: Primary key of the thread to load.
            user_id: ID of the user who owns the thread.

        Returns:
            The matching thread DTO, or None when no owned thread exists.
        """
        sql: LiteralString = """
            SELECT  chat_id, user_id, title, content, created_on, created_by,
                    updated_on, updated_by
            FROM    public.chat_thread
            WHERE   chat_id = %s
                AND user_id = %s
        """
        result = await self.execute_query(sql, (chat_id, user_id))
        if result:
            return ChatThreadDTO.from_dict(cast(dict[str, Any], result[0]))
        return None

    async def save(self, thread: ChatThreadDTO) -> dict[str, Any]:
        """Insert a new thread or update an existing thread owned by its user.

        Args:
            thread: Thread data to persist.

        Returns:
            The thread mapping, including its generated ID after insertion.
        """
        insert: LiteralString = """
            INSERT INTO public.chat_thread (
                user_id, title, content, created_on, created_by,
                updated_on, updated_by
            )
            VALUES (
                %(user_id)s, %(title)s, %(content)s, %(created_on)s,
                %(created_by)s, %(updated_on)s, %(updated_by)s
            )
            RETURNING chat_id
        """
        update: LiteralString = """
            UPDATE public.chat_thread SET
                title = %(title)s,
                content = %(content)s,
                updated_on = %(updated_on)s,
                updated_by = %(updated_by)s
            WHERE chat_id = %(chat_id)s
                AND user_id = %(user_id)s
        """
        data = thread.to_dict()
        content = data["content"]
        if content is not None:
            data["content"] = Jsonb(content)
        result = await self.insert_or_update(insert, update, data, key_field="chat_id")
        result["content"] = content
        return result

    async def delete(self, chat_id: int, user_id: int) -> bool:
        """Delete a thread only when it belongs to the requested user.

        Args:
            chat_id: Primary key of the thread to delete.
            user_id: ID of the user who must own the thread.

        Returns:
            True when a thread was deleted, or False when no match exists.
        """
        sql: LiteralString = """
            DELETE FROM public.chat_thread
            WHERE chat_id = %s
                AND user_id = %s
        """
        await self.connect()
        if self.conn:
            async with self.conn.cursor() as cur:
                await cur.execute(sql, (chat_id, user_id))
                deleted = cur.rowcount > 0
                await self.conn.commit()
            return deleted
        return False
