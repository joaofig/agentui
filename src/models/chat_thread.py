import asyncio
from typing import Any

from src.dtos.chat_thread import ChatThreadDTO
from src.repositories.postgres.chat_thread import ChatThreadRepository
from src.services.chat_thread_docx import create_chat_thread_docx
from src.services.chat_thread_pdf import create_chat_thread_pdf


class ChatThreadModel:
    repo: ChatThreadRepository = ChatThreadRepository()

    async def list(self, user_id: int) -> list[ChatThreadDTO]:
        """List chat threads belonging to a user.

        Args:
            user_id: ID of the user whose threads should be returned.

        Returns:
            The user's chat threads.
        """
        return await self.repo.list(user_id)

    async def load(self, chat_id: int, user_id: int) -> ChatThreadDTO | None:
        """Load a chat thread owned by a user.

        Args:
            chat_id: ID of the thread to load.
            user_id: ID of the user who owns the thread.

        Returns:
            The matching thread, or None when it does not exist.
        """
        return await self.repo.load(chat_id, user_id)

    async def export_docx(self, chat_id: int, user_id: int) -> bytes | None:
        """Export an owned chat thread as an in-memory Word document.

        Args:
            chat_id: ID of the thread to export.
            user_id: ID of the user who owns the thread.

        Returns:
            The DOCX file contents, or None when no owned thread exists.
        """
        thread = await self.load(chat_id, user_id)
        if thread is None:
            return None
        return await asyncio.to_thread(create_chat_thread_docx, thread)

    async def export_pdf(self, chat_id: int, user_id: int) -> bytes | None:
        """Export an owned chat thread as an in-memory PDF document.

        Args:
            chat_id: ID of the thread to export.
            user_id: ID of the user who owns the thread.

        Returns:
            The PDF file contents, or None when no owned thread exists.
        """
        thread = await self.load(chat_id, user_id)
        if thread is None:
            return None
        return await asyncio.to_thread(create_chat_thread_pdf, thread)

    async def save(self, thread: ChatThreadDTO) -> dict[str, Any]:
        """Persist a chat thread.

        Args:
            thread: Thread data to save.

        Returns:
            The saved thread mapping, including its generated ID when inserted.
        """
        return await self.repo.save(thread)

    async def delete(self, chat_id: int, user_id: int) -> bool:
        """Delete a chat thread owned by a user.

        Args:
            chat_id: ID of the thread to delete.
            user_id: ID of the user who owns the thread.

        Returns:
            True when the thread was deleted, otherwise False.
        """
        return await self.repo.delete(chat_id, user_id)
