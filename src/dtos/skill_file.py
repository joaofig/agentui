from datetime import datetime
from typing import Any, Self

from pydantic import Field

from src.dtos.base import BaseDTO


class SkillFileDTO(BaseDTO):
    """Transfer object for a file attached to a skill."""

    skill_file_id: int = 0
    skill_id: int = 0
    org_id: int = 0
    path: str = ""
    content: bytes = b""
    mime: str = ""
    created_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Create a skill-file DTO from a database row mapping.

        Args:
            data: Mapping containing file, parent, and audit fields.

        Returns:
            A DTO populated from the supplied row.
        """
        return cls(
            skill_file_id=data.get("skill_file_id", 0),
            skill_id=data.get("skill_id", 0),
            org_id=data.get("org_id", 0),
            path=data.get("path", ""),
            content=data.get("content", b""),
            mime=data.get("mime", ""),
            created_on=data.get("created_on", datetime.now().astimezone()),
            created_by=data.get("created_by", ""),
            updated_on=data.get("updated_on", datetime.now().astimezone()),
            updated_by=data.get("updated_by", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert file data and audit metadata to a mapping.

        Returns:
            The skill-file fields keyed by their DTO names.
        """
        return {
            "skill_file_id": self.skill_file_id,
            "skill_id": self.skill_id,
            "org_id": self.org_id,
            "path": self.path,
            "content": self.content,
            "mime": self.mime,
            "created_on": self.created_on,
            "created_by": self.created_by,
            "updated_on": self.updated_on,
            "updated_by": self.updated_by,
        }
