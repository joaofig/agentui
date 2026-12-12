from datetime import datetime
from typing import Any, Self

from pydantic import Field

from src.dtos.base import BaseDTO


class RagEvaluationCaseDTO(BaseDTO):
    """Transfer object for a row in the `rag_evaluation_case` table."""

    rag_eval_case_id: int = 0
    org_id: int = 0
    title: str = ""
    description: str | None = None
    user_input: str = ""
    reference: str | None = None
    reference_contexts: list[str] | None = None
    created_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Create a case DTO from a database row mapping.

        Args:
            data: Mapping containing `rag_evaluation_case` table columns.

        Returns:
            A DTO populated from the supplied columns.
        """
        return cls(
            rag_eval_case_id=data.get("rag_eval_case_id", 0),
            org_id=data.get("org_id", 0),
            title=data.get("title", ""),
            description=data.get("description"),
            user_input=data.get("user_input", ""),
            reference=data.get("reference"),
            reference_contexts=data.get("reference_contexts"),
            created_on=data.get("created_on", datetime.now().astimezone()),
            created_by=data.get("created_by", ""),
            updated_on=data.get("updated_on", datetime.now().astimezone()),
            updated_by=data.get("updated_by", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert the DTO to a mapping using the table's column names.

        Returns:
            A mapping suitable for PostgreSQL query parameters.
        """
        return {
            "rag_eval_case_id": self.rag_eval_case_id,
            "org_id": self.org_id,
            "title": self.title,
            "description": self.description,
            "user_input": self.user_input,
            "reference": self.reference,
            "reference_contexts": self.reference_contexts,
            "created_on": self.created_on,
            "created_by": self.created_by,
            "updated_on": self.updated_on,
            "updated_by": self.updated_by,
        }
