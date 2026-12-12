from datetime import datetime
from typing import Any, Literal, Self

from pydantic import Field

from src.dtos.base import BaseDTO


class RagEvaluationExecutionDTO(BaseDTO):
    """Transfer object for a row in the `rag_evaluation_execution` table."""

    rag_eval_execution_id: int = 0
    rag_eval_case_id: int = 0
    user_input: str = ""
    reference: str | None = None
    reference_contexts: list[str] | None = None
    response: str | None = None
    retrieved_contexts: list[str] | None = None
    retrieval_metadata: list[dict[str, Any]] | None = None
    configuration: dict[str, Any] = Field(default_factory=dict)
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    error_message: str | None = None
    started_on: datetime | None = None
    finished_on: datetime | None = None
    created_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Create an execution DTO from a database row mapping.

        Args:
            data: Mapping containing `rag_evaluation_execution` table columns.

        Returns:
            A DTO populated from the supplied columns.
        """
        return cls(
            rag_eval_execution_id=data.get("rag_eval_execution_id", 0),
            rag_eval_case_id=data.get("rag_eval_case_id", 0),
            user_input=data.get("user_input", ""),
            reference=data.get("reference"),
            reference_contexts=data.get("reference_contexts"),
            response=data.get("response"),
            retrieved_contexts=data.get("retrieved_contexts"),
            retrieval_metadata=data.get("retrieval_metadata"),
            configuration=data.get("configuration", {}),
            status=data.get("status", "pending"),
            error_message=data.get("error_message"),
            started_on=data.get("started_on"),
            finished_on=data.get("finished_on"),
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
            "rag_eval_execution_id": self.rag_eval_execution_id,
            "rag_eval_case_id": self.rag_eval_case_id,
            "user_input": self.user_input,
            "reference": self.reference,
            "reference_contexts": self.reference_contexts,
            "response": self.response,
            "retrieved_contexts": self.retrieved_contexts,
            "retrieval_metadata": self.retrieval_metadata,
            "configuration": self.configuration,
            "status": self.status,
            "error_message": self.error_message,
            "started_on": self.started_on,
            "finished_on": self.finished_on,
            "created_on": self.created_on,
            "created_by": self.created_by,
            "updated_on": self.updated_on,
            "updated_by": self.updated_by,
        }
