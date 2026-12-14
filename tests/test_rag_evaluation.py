import asyncio
import unittest
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.services.rag_evaluation import RagEvaluationService
from src.services.rag_evaluation_rag import DirectRagResult, RagEvaluationSource


class RagEvaluationServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        """Prepare scoped collaborators and capture persisted lifecycle states."""
        self.case = RagEvaluationCaseDTO(
            rag_eval_case_id=7,
            org_id=42,
            title="Invoice delivery",
            user_input="How is an invoice sent?",
            reference="Invoices are sent by email.",
            reference_contexts=["Invoices are delivered by email."],
        )
        self.direct_result = DirectRagResult(
            answer="Invoices are sent by email.",
            contexts=["Invoices are delivered by email."],
            sources=[
                RagEvaluationSource(
                    position=1,
                    chunk_id=8,
                    document_id=5,
                    title="Billing handbook",
                    file_name="billing.pdf",
                    page_ini=2,
                    page_end=2,
                    search_type="hybrid",
                    score=0.93,
                )
            ],
        )
        self.case_model = SimpleNamespace(load=AsyncMock(return_value=self.case))
        self.execution_states: list[RagEvaluationExecutionDTO] = []
        self.metric_rows: list[RagEvaluationMetricDTO] = []
        self.events: list[str] = []
        self.next_execution_id = 80

        async def save_execution(
            execution: RagEvaluationExecutionDTO, org_id: int
        ) -> dict[str, object]:
            self.execution_states.append(execution.model_copy(deep=True))
            self.events.append(f"execution:{execution.status}")
            if execution.rag_eval_execution_id == 0:
                self.next_execution_id += 1
                return {"rag_eval_execution_id": self.next_execution_id}
            return execution.to_dict()

        async def save_metric(
            metric: RagEvaluationMetricDTO, rag_eval_case_id: int, org_id: int
        ) -> dict[str, object]:
            self.metric_rows.append(metric.model_copy(deep=True))
            self.events.append(f"metric:{metric.metric_name}")
            return metric.to_dict()

        self.execution_repository = SimpleNamespace(
            save=AsyncMock(side_effect=save_execution)
        )
        self.metric_repository = SimpleNamespace(
            save=AsyncMock(side_effect=save_metric)
        )
        self.rag_adapter = SimpleNamespace(
            configuration={
                "provider": "openai-compatible",
                "model": "answer-model",
                "retrieval_limit": 5,
                "prompt_version": "direct-rag-v1",
            },
            run=AsyncMock(side_effect=self._run_rag),
        )
        self.metrics_adapter = SimpleNamespace(
            configuration={
                "provider": "openai-compatible",
                "model": "judge-model",
                "embedding_model": "embedding-model",
                "metrics": ["faithfulness", "response_relevancy"],
                "ragas_version": "0.4.4",
            },
            score=AsyncMock(side_effect=self._score_metrics),
        )
        self.service = RagEvaluationService(
            case_model=self.case_model,
            execution_repository=self.execution_repository,
            metric_repository=self.metric_repository,
            rag_adapter=self.rag_adapter,
            metrics_adapter=self.metrics_adapter,
        )

    async def _run_rag(self, question: str, org_id: int) -> DirectRagResult:
        self.events.append("retrieval")
        return self.direct_result

    async def _score_metrics(
        self, execution: RagEvaluationExecutionDTO
    ) -> list[RagEvaluationMetricDTO]:
        self.events.append("scoring")
        return [
            RagEvaluationMetricDTO(
                rag_eval_execution_id=execution.rag_eval_execution_id,
                metric_name=metric_name,
                status="succeeded",
                numeric_value=0.75,
            )
            for metric_name in (
                "faithfulness",
                "response_relevancy",
                "context_precision",
                "context_recall",
            )
        ]

    def _as_current_user(self, org_id: int = 42):
        return (
            patch("src.services.rag_evaluation.get_org_id", return_value=org_id),
            patch("src.services.rag_evaluation.get_user_name", return_value="alice"),
        )

    async def test_persists_ordered_snapshot_then_metrics_and_completes(self) -> None:
        """Persist pending/running snapshots and each metric before completion."""
        org_context, user_context = self._as_current_user()
        with org_context, user_context:
            result = await self.service.run(case_id=7, org_id=42)

        self.assertEqual(result.status, "completed", result.error_message)
        self.assertEqual(result.rag_eval_execution_id, 81)
        self.assertEqual(result.user_input, self.case.user_input)
        self.assertEqual(result.reference, self.case.reference)
        self.assertEqual(result.reference_contexts, self.case.reference_contexts)
        self.assertEqual(result.response, self.direct_result.answer)
        self.assertEqual(result.retrieved_contexts, self.direct_result.contexts)
        self.assertEqual(
            result.retrieval_metadata,
            [asdict(source) for source in self.direct_result.sources],
        )
        self.assertEqual(
            [state.status for state in self.execution_states],
            ["pending", "running", "running", "completed"],
        )
        self.assertIsNone(self.execution_states[0].response)
        self.assertEqual(self.execution_states[2].response, self.direct_result.answer)
        self.assertLess(
            self.events.index("execution:running", 2), self.events.index("scoring")
        )
        self.assertEqual(len(self.metric_rows), 4)
        self.assertTrue(
            all(
                row.rag_eval_execution_id == result.rag_eval_execution_id
                for row in self.metric_rows
            )
        )
        self.assertEqual(self.rag_adapter.run.await_args.kwargs, {"org_id": 42})
        self.assertEqual(
            self.rag_adapter.run.await_args.args,
            ("How is an invoice sent?",),
        )
        self.case_model.load.assert_awaited_once_with(rag_eval_case_id=7, org_id=42)
        self.assertEqual(self.execution_states[0].created_by, "alice")
        self.assertEqual(
            self.execution_states[0].configuration["evaluation_type"], "direct_rag"
        )
        self.assertNotIn("api_key", str(self.execution_states[0].configuration).lower())
        self.assertTrue(result.started_on)
        self.assertTrue(result.finished_on)

    async def test_rejects_untrusted_organization_and_foreign_case(self) -> None:
        """Reject mismatched app context and absent organization-owned cases."""
        org_context, user_context = self._as_current_user()
        with org_context, user_context, self.assertRaises(PermissionError):
            await self.service.run(case_id=7, org_id=99)
        self.case_model.load.assert_not_awaited()
        self.execution_repository.save.assert_not_awaited()

        self.case_model.load.return_value = None
        org_context, user_context = self._as_current_user()
        with org_context, user_context, self.assertRaises(LookupError):
            await self.service.run(case_id=7, org_id=42)
        self.execution_repository.save.assert_not_awaited()
        self.rag_adapter.run.assert_not_awaited()

    async def test_generation_failure_marks_run_failed_without_leaking_secret(
        self,
    ) -> None:
        """Persist a sanitized failure when direct-RAG generation raises."""
        self.rag_adapter.run.side_effect = RuntimeError("api_key=secret-value")
        org_context, user_context = self._as_current_user()
        with (
            org_context,
            user_context,
            patch.dict("os.environ", {"OPENAI_API_KEY": "secret-value"}),
        ):
            result = await self.service.run(case_id=7, org_id=42)

        self.assertEqual(result.status, "failed")
        self.assertIn("RuntimeError", result.error_message or "")
        self.assertNotIn("secret-value", result.error_message or "")
        self.assertEqual(self.execution_states[-1].status, "failed")
        self.assertTrue(result.finished_on)
        self.metrics_adapter.score.assert_not_awaited()

    async def test_metric_failure_fails_run_after_all_outcomes_are_saved(self) -> None:
        """Persist all per-metric outcomes and fail the run for a failed metric."""

        async def score_with_failure(
            execution: RagEvaluationExecutionDTO,
        ) -> list[RagEvaluationMetricDTO]:
            metrics = await self._score_metrics(execution)
            return [
                metrics[0].model_copy(
                    update={
                        "status": "failed",
                        "numeric_value": None,
                        "error_message": "Judge unavailable.",
                    }
                ),
                *metrics[1:],
            ]

        self.metrics_adapter.score.side_effect = score_with_failure
        org_context, user_context = self._as_current_user()
        with org_context, user_context:
            result = await self.service.run(case_id=7, org_id=42)

        self.assertEqual(result.status, "failed")
        self.assertEqual(len(self.metric_rows), 4)
        self.assertIn("faithfulness", result.error_message or "")
        self.assertIn("Judge unavailable", result.error_message or "")

    async def test_partial_metric_persistence_is_preserved_and_run_fails(self) -> None:
        """Keep prior metric writes when a later metric insert fails."""

        async def save_one_then_fail(
            metric: RagEvaluationMetricDTO, rag_eval_case_id: int, org_id: int
        ) -> dict[str, object]:
            if self.metric_rows:
                raise RuntimeError("metric storage unavailable")
            self.metric_rows.append(metric.model_copy(deep=True))
            return metric.to_dict()

        self.metric_repository.save.side_effect = save_one_then_fail
        org_context, user_context = self._as_current_user()
        with org_context, user_context:
            result = await self.service.run(case_id=7, org_id=42)

        self.assertEqual(result.status, "failed")
        self.assertEqual(len(self.metric_rows), 1)
        self.assertIn("metric storage unavailable", result.error_message or "")
        self.assertEqual(self.execution_states[-1].status, "failed")

    async def test_cancellation_attempts_failure_persistence_then_reraises(
        self,
    ) -> None:
        """Attempt to persist a failed state before propagating cancellation."""
        self.rag_adapter.run.side_effect = asyncio.CancelledError
        org_context, user_context = self._as_current_user()
        with (
            org_context,
            user_context,
            self.assertRaises(asyncio.CancelledError),
        ):
            await self.service.run(case_id=7, org_id=42)

        self.assertEqual(self.execution_states[-1].status, "failed")
        self.assertIn("cancel", self.execution_states[-1].error_message or "")
        self.assertTrue(self.execution_states[-1].finished_on)

    async def test_each_call_creates_a_separate_execution(self) -> None:
        """Keep repeated manual runs as separate persisted snapshots."""
        org_context, user_context = self._as_current_user()
        with org_context, user_context:
            first = await self.service.run(case_id=7, org_id=42)
            second = await self.service.run(case_id=7, org_id=42)

        self.assertEqual(first.status, "completed", first.error_message)
        self.assertEqual(second.status, "completed", second.error_message)
        self.assertNotEqual(
            first.rag_eval_execution_id,
            second.rag_eval_execution_id,
        )


if __name__ == "__main__":
    unittest.main()
