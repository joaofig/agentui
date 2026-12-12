from datetime import datetime
from typing import Any, Literal, Self

from pydantic import Field, FiniteFloat

from src.dtos.base import ReadOnlyDTO


class RagEvaluationMetricDTO(ReadOnlyDTO):
    """Transfer object for a row in the `rag_evaluation_metric` table."""

    rag_eval_metric_id: int = 0
    rag_eval_execution_id: int = 0
    metric_name: str = ""
    status: Literal["succeeded", "failed", "skipped"]
    numeric_value: FiniteFloat | None = None
    text_value: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    created_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Create a metric DTO from a database row mapping.

        Args:
            data: Mapping containing `rag_evaluation_metric` table columns.

        Returns:
            A DTO populated from the supplied columns.
        """
        return cls(
            rag_eval_metric_id=data.get("rag_eval_metric_id", 0),
            rag_eval_execution_id=data.get("rag_eval_execution_id", 0),
            metric_name=data.get("metric_name", ""),
            status=data["status"],
            numeric_value=data.get("numeric_value"),
            text_value=data.get("text_value"),
            details=data.get("details", {}),
            error_message=data.get("error_message"),
            created_on=data.get("created_on", datetime.now().astimezone()),
            created_by=data.get("created_by", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert the DTO to a mapping using the table's column names.

        Returns:
            A mapping suitable for PostgreSQL query parameters.
        """
        return {
            "rag_eval_metric_id": self.rag_eval_metric_id,
            "rag_eval_execution_id": self.rag_eval_execution_id,
            "metric_name": self.metric_name,
            "status": self.status,
            "numeric_value": self.numeric_value,
            "text_value": self.text_value,
            "details": self.details,
            "error_message": self.error_message,
            "created_on": self.created_on,
            "created_by": self.created_by,
        }
