import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import evaluate_rag
from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.dtos.search_hit import SearchHit


class FakeScorer:
    """RAGAS-like test scorer with a configurable async result."""

    def __init__(self, value: float = 0.75, error: Exception | None = None) -> None:
        self.value = value
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def ascore(self, **kwargs: Any) -> SimpleNamespace:
        """Return a configured score or raise the configured test error."""
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(value=self.value, reason=None)


def make_case(
    case_id: int = 12,
    reference: str | None = "The answer is in the source.",
) -> RagEvaluationCaseDTO:
    """Create a representative evaluation case for unit tests."""
    return RagEvaluationCaseDTO(
        rag_eval_case_id=case_id,
        org_id=7,
        title=f"Case {case_id}",
        user_input="What does the source say?",
        reference=reference,
        reference_contexts=["The source contains the answer."],
    )


def make_hit(content: str = "The source contains the answer.") -> SearchHit:
    """Create one ranked retrieval hit for unit tests."""
    return SearchHit(
        chunk_id=31,
        document_id=41,
        file_name="policy.pdf",
        title="Policy",
        page_ini=2,
        page_end=3,
        ordinal=5,
        content=content,
        score=0.93,
        search_type="hybrid",
        metadata={"section": "leave"},
    )


def make_scorers(
    failing_metric: str | None = None,
) -> dict[str, FakeScorer]:
    """Create one fake scorer for each metric the bulk job persists."""
    return {
        name: FakeScorer(
            error=RuntimeError("judge unavailable") if name == failing_metric else None
        )
        for name in evaluate_rag.METRIC_NAMES
    }


def make_client(answer: str = "Here is the source-backed answer.") -> SimpleNamespace:
    """Create a mock client with a successful asynchronous chat response."""
    return SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=AsyncMock(
                    return_value=SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(content=answer),
                            )
                        ]
                    )
                )
            )
        )
    )


class EvaluateRagCliTests(unittest.TestCase):
    def test_argument_parser_defaults_to_organization_one(self) -> None:
        """Use organization one unless the caller provides an override."""
        self.assertEqual(evaluate_rag.parse_args([]).org_id, 1)
        self.assertEqual(evaluate_rag.parse_args(["--org-id", "23"]).org_id, 23)

    def test_logging_targets_stdout_and_append_only_log_file(self) -> None:
        """Configure Loguru with both requested sinks and append semantics."""
        log_file = Path("output/evaluation.log")
        with (
            patch.object(evaluate_rag.logger, "remove") as remove,
            patch.object(evaluate_rag.logger, "add") as add,
        ):
            evaluate_rag.configure_logging(log_file)

        remove.assert_called_once_with()
        self.assertEqual(add.call_count, 2)
        self.assertIs(add.call_args_list[0].args[0], sys.stdout)
        self.assertEqual(add.call_args_list[1].args[0], log_file)
        self.assertEqual(add.call_args_list[1].kwargs["mode"], "a")


class EvaluateRagCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_evaluate_case_persists_execution_snapshot_and_all_scores(
        self,
    ) -> None:
        """Persist ordered retrieval data and four successful metric results."""
        case = make_case()
        hit = make_hit()
        rag_service = SimpleNamespace(search=AsyncMock(return_value=[hit]))
        client = make_client()
        scorers = make_scorers()
        execution_snapshots: list[dict[str, Any]] = []
        metric_rows: list[RagEvaluationMetricDTO] = []

        async def save_execution(
            execution: RagEvaluationExecutionDTO,
            org_id: int,
        ) -> dict[str, int]:
            execution_snapshots.append(execution.to_dict().copy())
            return {"rag_eval_execution_id": 83}

        async def save_metric(
            metric: RagEvaluationMetricDTO,
            rag_eval_case_id: int,
            org_id: int,
        ) -> dict[str, int]:
            metric_rows.append(metric)
            return {"rag_eval_metric_id": len(metric_rows)}

        execution_repository = SimpleNamespace(
            save=AsyncMock(side_effect=save_execution)
        )
        metric_repository = SimpleNamespace(save=AsyncMock(side_effect=save_metric))

        succeeded = await evaluate_rag.evaluate_case(
            case,
            7,
            rag_service,
            client,
            scorers,
            execution_repository,
            metric_repository,
        )

        self.assertTrue(succeeded)
        rag_service.search.assert_awaited_once_with(7, case.user_input, limit=5)
        self.assertEqual(
            [snapshot["status"] for snapshot in execution_snapshots],
            ["running", "completed"],
        )
        final_snapshot = execution_snapshots[-1]
        self.assertEqual(
            final_snapshot["response"], "Here is the source-backed answer."
        )
        self.assertEqual(final_snapshot["retrieved_contexts"], [hit.content])
        self.assertEqual(final_snapshot["retrieval_metadata"][0]["chunk_id"], 31)
        self.assertEqual(final_snapshot["retrieval_metadata"][0]["ordinal"], 5)
        self.assertEqual(
            {metric.metric_name for metric in metric_rows},
            set(evaluate_rag.METRIC_NAMES),
        )
        self.assertTrue(all(metric.status == "succeeded" for metric in metric_rows))
        self.assertTrue(all(metric.numeric_value == 0.75 for metric in metric_rows))
        self.assertTrue(
            all(metric.rag_eval_execution_id == 83 for metric in metric_rows)
        )

    async def test_empty_retrieval_and_missing_reference_skip_only_dependent_metrics(
        self,
    ) -> None:
        """Keep answer relevancy eligible when retrieval and reference are absent."""
        case = make_case(reference=None)
        rag_service = SimpleNamespace(search=AsyncMock(return_value=[]))
        client = make_client()
        scorers = make_scorers()
        metric_rows: list[RagEvaluationMetricDTO] = []

        async def save_execution(
            execution: RagEvaluationExecutionDTO,
            org_id: int,
        ) -> dict[str, int]:
            return {"rag_eval_execution_id": 84}

        async def save_metric(
            metric: RagEvaluationMetricDTO,
            rag_eval_case_id: int,
            org_id: int,
        ) -> dict[str, int]:
            metric_rows.append(metric)
            return {}

        succeeded = await evaluate_rag.evaluate_case(
            case,
            7,
            rag_service,
            client,
            scorers,
            SimpleNamespace(save=AsyncMock(side_effect=save_execution)),
            SimpleNamespace(save=AsyncMock(side_effect=save_metric)),
        )

        self.assertTrue(succeeded)
        statuses = {metric.metric_name: metric.status for metric in metric_rows}
        self.assertEqual(statuses["answer_relevancy"], "succeeded")
        self.assertEqual(statuses["faithfulness"], "skipped")
        self.assertEqual(statuses["context_precision"], "skipped")
        self.assertEqual(statuses["context_recall"], "skipped")
        self.assertEqual(len(scorers["answer_relevancy"].calls), 1)
        self.assertTrue(
            all(
                not scorer.calls
                for name, scorer in scorers.items()
                if name != "answer_relevancy"
            )
        )

    async def test_metric_failure_is_persisted_and_does_not_stop_later_metrics(
        self,
    ) -> None:
        """Continue scoring and storing other metrics after one judge fails."""
        case = make_case()
        rag_service = SimpleNamespace(search=AsyncMock(return_value=[make_hit()]))
        metric_rows: list[RagEvaluationMetricDTO] = []

        async def save_metric(
            metric: RagEvaluationMetricDTO,
            rag_eval_case_id: int,
            org_id: int,
        ) -> dict[str, int]:
            metric_rows.append(metric)
            return {}

        scorers = make_scorers(failing_metric="context_precision")
        succeeded = await evaluate_rag.evaluate_case(
            case,
            7,
            rag_service,
            make_client(),
            scorers,
            SimpleNamespace(save=AsyncMock(return_value={"rag_eval_execution_id": 85})),
            SimpleNamespace(save=AsyncMock(side_effect=save_metric)),
        )

        self.assertFalse(succeeded)
        statuses = {metric.metric_name: metric.status for metric in metric_rows}
        self.assertEqual(statuses["context_precision"], "failed")
        self.assertEqual(statuses["context_recall"], "succeeded")
        self.assertEqual(len(metric_rows), len(evaluate_rag.METRIC_NAMES))
        self.assertEqual(
            scorers["context_recall"].calls[0]["reference"], case.reference
        )

    async def test_retrieval_failure_is_saved_and_marked_on_each_metric(self) -> None:
        """Record retrieval failures on the execution and all metric rows."""
        case = make_case()
        rag_service = SimpleNamespace(
            search=AsyncMock(side_effect=RuntimeError("retrieval offline"))
        )
        execution_snapshots: list[dict[str, Any]] = []
        metric_rows: list[RagEvaluationMetricDTO] = []

        async def save_execution(
            execution: RagEvaluationExecutionDTO,
            org_id: int,
        ) -> dict[str, int]:
            execution_snapshots.append(execution.to_dict().copy())
            return {"rag_eval_execution_id": 86}

        async def save_metric(
            metric: RagEvaluationMetricDTO,
            rag_eval_case_id: int,
            org_id: int,
        ) -> dict[str, int]:
            metric_rows.append(metric)
            return {}

        client = make_client()
        succeeded = await evaluate_rag.evaluate_case(
            case,
            7,
            rag_service,
            client,
            make_scorers(),
            SimpleNamespace(save=AsyncMock(side_effect=save_execution)),
            SimpleNamespace(save=AsyncMock(side_effect=save_metric)),
        )

        self.assertFalse(succeeded)
        self.assertEqual(execution_snapshots[-1]["status"], "failed")
        self.assertEqual(execution_snapshots[-1]["error_message"], "retrieval offline")
        self.assertTrue(all(metric.status == "failed" for metric in metric_rows))
        self.assertTrue(
            all(metric.error_message == "retrieval offline" for metric in metric_rows)
        )
        client.chat.completions.create.assert_not_awaited()

    async def test_answer_generation_failure_retains_retrieval_snapshot(self) -> None:
        """Save retrieved passages even when answer generation cannot complete."""
        case = make_case()
        hit = make_hit()
        rag_service = SimpleNamespace(search=AsyncMock(return_value=[hit]))
        client = make_client()
        client.chat.completions.create.side_effect = RuntimeError("generation offline")
        execution_snapshots: list[dict[str, Any]] = []
        metric_rows: list[RagEvaluationMetricDTO] = []

        async def save_execution(
            execution: RagEvaluationExecutionDTO,
            org_id: int,
        ) -> dict[str, int]:
            execution_snapshots.append(execution.to_dict().copy())
            return {"rag_eval_execution_id": 87}

        async def save_metric(
            metric: RagEvaluationMetricDTO,
            rag_eval_case_id: int,
            org_id: int,
        ) -> dict[str, int]:
            metric_rows.append(metric)
            return {}

        succeeded = await evaluate_rag.evaluate_case(
            case,
            7,
            rag_service,
            client,
            make_scorers(),
            SimpleNamespace(save=AsyncMock(side_effect=save_execution)),
            SimpleNamespace(save=AsyncMock(side_effect=save_metric)),
        )

        self.assertFalse(succeeded)
        self.assertEqual(execution_snapshots[-1]["status"], "failed")
        self.assertEqual(execution_snapshots[-1]["retrieved_contexts"], [hit.content])
        self.assertEqual(execution_snapshots[-1]["error_message"], "generation offline")
        self.assertTrue(all(metric.status == "failed" for metric in metric_rows))

    async def test_metric_persistence_failure_does_not_block_other_metric_rows(
        self,
    ) -> None:
        """Attempt to persist every metric even if one database write fails."""
        case = make_case()
        execution = RagEvaluationExecutionDTO(
            rag_eval_execution_id=89,
            rag_eval_case_id=case.rag_eval_case_id,
            reference=case.reference,
            response="A response.",
            retrieved_contexts=["A context."],
        )
        attempted: list[str] = []

        async def save_metric(
            metric: RagEvaluationMetricDTO,
            rag_eval_case_id: int,
            org_id: int,
        ) -> dict[str, int]:
            attempted.append(metric.metric_name)
            if metric.metric_name == "faithfulness":
                raise RuntimeError("database temporarily unavailable")
            return {}

        succeeded = await evaluate_rag.score_and_persist_metrics(
            case,
            execution,
            7,
            make_scorers(),
            SimpleNamespace(save=AsyncMock(side_effect=save_metric)),
        )

        self.assertFalse(succeeded)
        self.assertEqual(attempted, list(evaluate_rag.METRIC_NAMES))


class EvaluateRagRunTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_is_scoped_closes_services_and_continues_after_case_error(
        self,
    ) -> None:
        """Continue through all cases and close the pool and OpenAI client."""
        cases = [make_case(1), make_case(2)]
        case_repository = SimpleNamespace(list=AsyncMock(return_value=cases))
        execution_repository = SimpleNamespace()
        metric_repository = SimpleNamespace()
        pool = SimpleNamespace(open=AsyncMock(), close=AsyncMock())
        client = SimpleNamespace(close=AsyncMock())
        rag_service = SimpleNamespace()
        evaluate_case_mock = AsyncMock(side_effect=[RuntimeError("first failed"), True])

        with (
            patch("evaluate_rag.PostgresPool", return_value=pool),
            patch("evaluate_rag.get_async_openai_client", return_value=client),
            patch(
                "evaluate_rag.RagEvaluationCaseRepository",
                return_value=case_repository,
            ),
            patch(
                "evaluate_rag.RagEvaluationExecutionRepository",
                return_value=execution_repository,
            ),
            patch(
                "evaluate_rag.RagEvaluationMetricRepository",
                return_value=metric_repository,
            ),
            patch("evaluate_rag.RagService", return_value=rag_service),
            patch("evaluate_rag.create_metric_scorers", return_value={}),
            patch("evaluate_rag.evaluate_case", evaluate_case_mock),
        ):
            succeeded = await evaluate_rag.run_evaluations(27)

        self.assertFalse(succeeded)
        pool.open.assert_awaited_once_with()
        pool.close.assert_awaited_once_with()
        client.close.assert_awaited_once_with()
        case_repository.list.assert_awaited_once_with(27)
        self.assertEqual(evaluate_case_mock.await_count, 2)
        self.assertEqual(
            [invocation.args[1] for invocation in evaluate_case_mock.await_args_list],
            [27, 27],
        )


if __name__ == "__main__":
    unittest.main()
