from datetime import datetime
from typing import Any, Self

from haystack.dataclasses import ChatMessage
from pydantic import Field

from dtos.base import BaseDTO


class ChatThreadDTO(BaseDTO):
    """Transfer object for a row in the `chat_thread` table."""

    chat_id: int = 0
    user_id: int = 0
    title: str = ""
    content: list[ChatMessage] = []
    created_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = "admin"
    updated_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = "admin"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Create a chat thread DTO from a database row mapping.

        Args:
            data: Mapping containing `chat_thread` table columns.

        Returns:
            A populated chat thread DTO.
        """
        content = data.get("content", [])
        return cls(
            chat_id=data.get("chat_id", 0),
            user_id=data.get("user_id", 0),
            title=data.get("title", ""),
            content=[ChatMessage.from_dict(msg) for msg in content],
            created_on=data.get("created_on", datetime.now().astimezone()),
            created_by=data.get("created_by", "admin"),
            updated_on=data.get("updated_on", datetime.now().astimezone()),
            updated_by=data.get("updated_by", "admin"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert the DTO to a mapping using the table's column names.

        Returns:
            A mapping suitable for PostgreSQL query parameters.
        """
        return {
            "chat_id": self.chat_id,
            "user_id": self.user_id,
            "title": self.title,
            "content": [msg.to_dict() for msg in self.content],
            "created_on": self.created_on,
            "created_by": self.created_by,
            "updated_on": self.updated_on,
            "updated_by": self.updated_by,
        }
