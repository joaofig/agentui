import asyncio
import os
import re
from dataclasses import asdict
from datetime import datetime
from typing import Any

from beartype import beartype
from loguru import logger
from nicemvvm.tools.user import get_user_name

from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.models.rag_evaluation_case import RagEvaluationCaseModel
from src.repositories.postgres.rag_evaluation_execution import (
    RagEvaluationExecutionRepository,
)
from src.repositories.postgres.rag_evaluation_metric import (
    RagEvaluationMetricRepository,
)
from src.services.rag_evaluation_metrics import RagEvaluationMetricsAdapter
from src.services.rag_evaluation_rag import DirectRagAdapter
from src.services.user import get_org_id


class RagEvaluationService:
    """Run and persist one direct-RAG evaluation for an owned case."""

    def __init__(
        self,
        case_model: RagEvaluationCaseModel | None = None,
        execution_repository: RagEvaluationExecutionRepository | None = None,
        metric_repository: RagEvaluationMetricRepository | None = None,
        rag_adapter: DirectRagAdapter | None = None,
        metrics_adapter: RagEvaluationMetricsAdapter | None = None,
    ) -> None:
        """Initialize the orchestration service and its collaborators.

        Args:
            case_model: Organization-scoped evaluation case model.
            execution_repository: Scoped execution persistence repository.
            metric_repository: Scoped per-metric persistence repository.
            rag_adapter: Direct-RAG retrieval and answer adapter.
            metrics_adapter: RAGAs metric scoring adapter.
        """
        self._case_model = case_model or RagEvaluationCaseModel()
        self._execution_repository = (
            execution_repository or RagEvaluationExecutionRepository()
        )
        self._metric_repository = metric_repository or RagEvaluationMetricRepository()
        self._rag_adapter = rag_adapter or DirectRagAdapter()
        self._metrics_adapter = metrics_adapter or RagEvaluationMetricsAdapter()

    @beartype
    async def run(self, case_id: int, org_id: int) -> RagEvaluationExecutionDTO:
        """Run direct RAG, score available metrics, and persist the execution.

        Args:
            case_id: Evaluation case to run.
            org_id: Organization expected to own the current user context and case.

        Returns:
            The completed or failed execution snapshot.

        Raises:
            PermissionError: If the requested organization differs from app context.
            LookupError: If no case with that ID belongs to the current organization.
            asyncio.CancelledError: After attempting to persist a failed state.
            Exception: If the initial pending execution cannot be persisted.
        """
        current_org_id = get_org_id()
        if org_id != current_org_id:
            raise PermissionError(
                "Evaluation case is outside the current organization."
            )

        case = await self._case_model.load(
            rag_eval_case_id=case_id,
            org_id=current_org_id,
        )
        if case is None or case.org_id != current_org_id:
            raise LookupError(
                "Evaluation case was not found in the current organization."
            )

        actor = get_user_name()
        now = datetime.now().astimezone()
        execution = RagEvaluationExecutionDTO(
            rag_eval_case_id=case.rag_eval_case_id,
            user_input=case.user_input,
            reference=case.reference,
            reference_contexts=case.reference_contexts,
            configuration=self._configuration(),
            status="pending",
            created_on=now,
            created_by=actor,
            updated_on=now,
            updated_by=actor,
        )

        await self._save_execution(execution, current_org_id)

        try:
            execution.status = "running"
            execution.started_on = datetime.now().astimezone()
            self._touch(execution, actor)
            await self._save_execution(execution, current_org_id)

            rag_result = await self._rag_adapter.run(
                case.user_input, org_id=current_org_id
            )
            execution.response = rag_result.answer
            execution.retrieved_contexts = rag_result.contexts
            execution.retrieval_metadata = [
                asdict(source) for source in rag_result.sources
            ]
            self._touch(execution, actor)
            await self._save_execution(execution, current_org_id)

            metric_results = await self._metrics_adapter.score(execution)
            for metric in metric_results:
                if metric.rag_eval_execution_id != execution.rag_eval_execution_id:
                    raise ValueError(
                        "RAGAs metric result does not belong to this execution."
                    )
                metric.created_by = actor
                metric.created_on = datetime.now().astimezone()
                if metric.status == "failed":
                    metric.error_message = self._sanitize_message(
                        metric.error_message
                        or "Metric failed without an error message."
                    )
                await self._metric_repository.save(
                    metric,
                    rag_eval_case_id=case.rag_eval_case_id,
                    org_id=current_org_id,
                )

            failed_metrics = [
                metric for metric in metric_results if metric.status == "failed"
            ]
            if failed_metrics:
                details = "; ".join(
                    f"{metric.metric_name}: {metric.error_message or 'Metric failed.'}"
                    for metric in failed_metrics
                )
                execution.status = "failed"
                execution.error_message = self._sanitize_error(
                    RuntimeError(f"RAGAs metrics failed: {details}")
                )
            else:
                execution.status = "completed"
                execution.error_message = None
            execution.finished_on = datetime.now().astimezone()
            self._touch(execution, actor)
            await self._save_execution(execution, current_org_id)
        except asyncio.CancelledError:
            await self._mark_failed(
                execution,
                current_org_id,
                actor,
                RuntimeError("Evaluation run was cancelled."),
            )
            raise
        except Exception as error:
            await self._mark_failed(execution, current_org_id, actor, error)
            return execution

        return execution

    def _configuration(self) -> dict[str, Any]:
        return {
            "evaluation_type": "direct_rag",
            "retrieval": self._rag_adapter.configuration,
            "scoring": self._metrics_adapter.configuration,
        }

    async def _save_execution(
        self,
        execution: RagEvaluationExecutionDTO,
        org_id: int,
    ) -> None:
        is_new = execution.rag_eval_execution_id <= 0
        saved = await self._execution_repository.save(execution, org_id=org_id)
        if is_new:
            execution_id = saved.get("rag_eval_execution_id")
            if not isinstance(execution_id, int) or execution_id <= 0:
                raise ValueError("Execution repository did not return a valid ID.")
            execution.rag_eval_execution_id = execution_id

    async def _mark_failed(
        self,
        execution: RagEvaluationExecutionDTO,
        org_id: int,
        actor: str,
        error: BaseException,
    ) -> None:
        execution.status = "failed"
        execution.error_message = self._sanitize_error(error)
        execution.finished_on = datetime.now().astimezone()
        self._touch(execution, actor)
        try:
            await self._save_execution(execution, org_id)
        except Exception, asyncio.CancelledError:
            logger.exception("Could not persist failed RAG evaluation state.")

    @staticmethod
    def _touch(execution: RagEvaluationExecutionDTO, actor: str) -> None:
        execution.updated_on = datetime.now().astimezone()
        execution.updated_by = actor

    @staticmethod
    def _sanitize_error(error: BaseException) -> str:
        message = RagEvaluationService._sanitize_message(str(error))
        return f"{type(error).__name__}: {message}"

    @staticmethod
    def _sanitize_message(message: str) -> str:
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            message = message.replace(api_key, "[redacted]")
        message = re.sub(
            r"(?i)\bBearer\s+[^\s,;]+",
            "Bearer [redacted]",
            message,
        )
        message = re.sub(
            r"(?i)\b(?:sk|rk)-[A-Za-z0-9_-]{8,}\b",
            "[redacted]",
            message,
        )
        message = re.sub(
            r"(?i)(api[_-]?key|token|password)\s*[:=]\s*[^\s,;]+",
            r"\1=[redacted]",
            message,
        )
        message = message.strip()[:500]
        return message or "No further details."
