from datetime import datetime
from typing import Any

import pytest
from pydantic import ValidationError

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO


def test_case_dto_round_trips_database_row() -> None:
    """Preserve all case fields when mapping between rows and DTOs."""
    created_on = datetime(
        2026, 12, 12, 10, 0, tzinfo=datetime.now().astimezone().tzinfo
    )
    updated_on = datetime(
        2026, 12, 12, 10, 30, tzinfo=datetime.now().astimezone().tzinfo
    )
    row: dict[str, Any] = {
        "rag_eval_case_id": 4,
        "org_id": 9,
        "title": "Billing answer",
        "description": None,
        "user_input": "How does billing work?",
        "reference": "Billing is monthly.",
        "reference_contexts": ["Billing is monthly.", "Invoices arrive by email."],
        "created_on": created_on,
        "created_by": "alice",
        "updated_on": updated_on,
        "updated_by": "bob",
    }

    assert RagEvaluationCaseDTO.from_dict(row).to_dict() == row


def test_execution_dto_round_trips_snapshots_and_metadata() -> None:
    """Preserve ordered snapshots, metadata, configuration, and timestamps."""
    created_on = datetime.now().astimezone()
    started_on = datetime(2026, 12, 12, 10, 0, tzinfo=created_on.tzinfo)
    finished_on = datetime(2026, 12, 12, 10, 1, tzinfo=created_on.tzinfo)
    row: dict[str, Any] = {
        "rag_eval_execution_id": 7,
        "rag_eval_case_id": 4,
        "user_input": "How does billing work?",
        "reference": "Billing is monthly.",
        "reference_contexts": ["Billing is monthly."],
        "response": "Customers are billed monthly.",
        "retrieved_contexts": ["First passage", "Second passage"],
        "retrieval_metadata": [
            {"document_id": 11, "score": 0.9},
            {"document_id": 12, "score": 0.7},
        ],
        "configuration": {"model": "model-x", "top_k": 2},
        "status": "completed",
        "error_message": None,
        "started_on": started_on,
        "finished_on": finished_on,
        "created_on": created_on,
        "created_by": "alice",
        "updated_on": created_on,
        "updated_by": "bob",
    }

    assert RagEvaluationExecutionDTO.from_dict(row).to_dict() == row


@pytest.mark.parametrize(
    ("status", "numeric_value", "text_value", "error_message"),
    [
        ("succeeded", 0.75, None, None),
        ("succeeded", None, "excellent", None),
        ("failed", None, None, "Metric computation failed."),
        ("skipped", None, None, "Missing reference."),
    ],
)
def test_metric_dto_round_trips_outcome(
    status: str,
    numeric_value: float | None,
    text_value: str | None,
    error_message: str | None,
) -> None:
    """Preserve numeric, textual, failed, and skipped metric outcomes."""
    row: dict[str, Any] = {
        "rag_eval_metric_id": 3,
        "rag_eval_execution_id": 7,
        "metric_name": "faithfulness",
        "status": status,
        "numeric_value": numeric_value,
        "text_value": text_value,
        "details": {"threshold": 0.5},
        "error_message": error_message,
        "created_on": datetime.now().astimezone(),
        "created_by": "alice",
    }

    assert RagEvaluationMetricDTO.from_dict(row).to_dict() == row


def test_json_defaults_are_independent() -> None:
    """Give each DTO instance independent object-valued JSON defaults."""
    first_execution = RagEvaluationExecutionDTO()
    second_execution = RagEvaluationExecutionDTO()
    first_metric = RagEvaluationMetricDTO(status="succeeded")
    second_metric = RagEvaluationMetricDTO(status="succeeded")

    first_execution.configuration["model"] = "model-x"
    first_metric.details["threshold"] = 0.5

    assert second_execution.configuration == {}
    assert second_metric.details == {}


def test_context_arrays_preserve_null_and_empty_values() -> None:
    """Keep unavailable contexts distinct from explicitly empty contexts."""
    unavailable = RagEvaluationCaseDTO.from_dict({"reference_contexts": None})
    empty = RagEvaluationCaseDTO.from_dict({"reference_contexts": []})

    assert unavailable.to_dict()["reference_contexts"] is None
    assert empty.to_dict()["reference_contexts"] == []


def test_execution_defaults_match_pending_empty_run() -> None:
    """Initialize new executions with an empty configuration and pending state."""
    execution = RagEvaluationExecutionDTO()

    assert execution.configuration == {}
    assert execution.status == "pending"
    assert execution.created_on.tzinfo is not None
    assert execution.updated_on.tzinfo is not None


def test_metric_requires_a_status() -> None:
    """Require a status because the metric table has no status default."""
    with pytest.raises(ValidationError):
        RagEvaluationMetricDTO.model_validate({})


@pytest.mark.parametrize(
    "data",
    [
        {"status": "unknown"},
        {"status": "succeeded", "numeric_value": float("inf")},
        {"status": "succeeded", "numeric_value": float("nan")},
        {"status": "succeeded", "details": []},
    ],
)
def test_metric_dto_rejects_invalid_status_values_and_details(
    data: dict[str, Any],
) -> None:
    """Reject invalid statuses, non-finite scores, and non-object details."""
    with pytest.raises(ValidationError):
        RagEvaluationMetricDTO.model_validate(data)


def test_execution_dto_validates_json_shapes() -> None:
    """Validate array and object shapes declared for JSON execution columns."""
    with pytest.raises(ValidationError):
        RagEvaluationExecutionDTO.model_validate(
            {"reference_contexts": {"not": "an array"}}
        )
    with pytest.raises(ValidationError):
        RagEvaluationExecutionDTO.model_validate({"retrieved_contexts": "not an array"})
    with pytest.raises(ValidationError):
        RagEvaluationExecutionDTO.model_validate(
            {"retrieval_metadata": ["not an object"]}
        )
    with pytest.raises(ValidationError):
        RagEvaluationExecutionDTO.model_validate({"configuration": []})
