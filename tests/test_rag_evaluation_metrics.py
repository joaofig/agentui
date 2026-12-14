import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openai import AsyncOpenAI

from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.services import rag_evaluation_metrics as metrics_module
from src.services.rag_evaluation_metrics import (
    ConfiguredOpenAIEmbeddings,
    RagEvaluationMetricsAdapter,
)


class RagEvaluationMetricsAdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        """Prepare a complete execution snapshot and injectable client."""
        self.client = object()
        self.execution = RagEvaluationExecutionDTO(
            rag_eval_execution_id=71,
            user_input="How is an invoice sent?",
            reference="Invoices are sent by email.",
            response="Invoices are sent by email.",
            retrieved_contexts=["Invoices are delivered by email."],
        )

    async def test_configured_embeddings_accept_an_async_openai_client(self) -> None:
        """Construct the RAGAs adapter with application model dimensions."""
        client = AsyncOpenAI(api_key="test-key")
        try:
            embeddings = ConfiguredOpenAIEmbeddings(
                client=client,
                model="embedding-model",
                dimensions=768,
            )
        finally:
            await client.close()

        self.assertEqual(embeddings.model, "embedding-model")
        self.assertEqual(embeddings._dimensions, 768)

    async def test_scores_all_metrics_with_case_snapshot_inputs(self) -> None:
        """Use the saved question, answer, contexts, and reference for scoring."""
        scores = (0.9, 0.8, 0.7, 0.6)
        with (
            patch.object(
                metrics_module, "llm_factory", return_value="llm"
            ) as llm_factory,
            patch.object(
                metrics_module,
                "ConfiguredOpenAIEmbeddings",
                return_value="embeddings",
            ) as embedding_factory,
            patch.object(metrics_module, "Faithfulness") as faithfulness,
            patch.object(metrics_module, "AnswerRelevancy") as relevancy,
            patch.object(metrics_module, "ContextPrecisionWithReference") as precision,
            patch.object(metrics_module, "ContextRecall") as recall,
        ):
            metric_mocks = [
                faithfulness.return_value,
                relevancy.return_value,
                precision.return_value,
                recall.return_value,
            ]
            for metric, score in zip(metric_mocks, scores, strict=True):
                metric.ascore = AsyncMock(return_value=SimpleNamespace(value=score))

            adapter = RagEvaluationMetricsAdapter(
                client=self.client,
                model="judge-model",
                embedding_model="embedding-model",
                embedding_dimensions=768,
            )
            results = await adapter.score(self.execution)

        self.assertEqual(
            [(row.metric_name, row.status, row.numeric_value) for row in results],
            [
                ("faithfulness", "succeeded", 0.9),
                ("response_relevancy", "succeeded", 0.8),
                ("context_precision", "succeeded", 0.7),
                ("context_recall", "succeeded", 0.6),
            ],
        )
        self.assertEqual(
            [row.rag_eval_execution_id for row in results], [71, 71, 71, 71]
        )
        llm_factory.assert_called_once_with(
            "judge-model", provider="openai", client=self.client
        )
        embedding_factory.assert_called_once_with(
            client=self.client, model="embedding-model", dimensions=768
        )
        metric_mocks[0].ascore.assert_awaited_once_with(
            user_input="How is an invoice sent?",
            response="Invoices are sent by email.",
            retrieved_contexts=["Invoices are delivered by email."],
        )
        metric_mocks[1].ascore.assert_awaited_once_with(
            user_input="How is an invoice sent?",
            response="Invoices are sent by email.",
        )
        metric_mocks[2].ascore.assert_awaited_once_with(
            user_input="How is an invoice sent?",
            reference="Invoices are sent by email.",
            retrieved_contexts=["Invoices are delivered by email."],
        )
        metric_mocks[3].ascore.assert_awaited_once_with(
            user_input="How is an invoice sent?",
            reference="Invoices are sent by email.",
            retrieved_contexts=["Invoices are delivered by email."],
        )

    async def test_reference_contexts_do_not_substitute_for_reference_answer(
        self,
    ) -> None:
        """Skip reference metrics when only reference contexts are available."""
        execution = self.execution.model_copy(
            update={"reference": None, "reference_contexts": ["Reference source"]}
        )
        with (
            patch.object(metrics_module, "llm_factory", return_value="llm"),
            patch.object(
                metrics_module,
                "ConfiguredOpenAIEmbeddings",
                return_value="embeddings",
            ),
            patch.object(metrics_module, "Faithfulness") as faithfulness,
            patch.object(metrics_module, "AnswerRelevancy") as relevancy,
            patch.object(metrics_module, "ContextPrecisionWithReference") as precision,
            patch.object(metrics_module, "ContextRecall") as recall,
        ):
            faithfulness.return_value.ascore = AsyncMock(
                return_value=SimpleNamespace(value=0.9)
            )
            relevancy.return_value.ascore = AsyncMock(
                return_value=SimpleNamespace(value=0.8)
            )
            adapter = RagEvaluationMetricsAdapter(client=self.client)
            results = await adapter.score(execution)

        self.assertEqual(
            [(row.metric_name, row.status) for row in results],
            [
                ("faithfulness", "succeeded"),
                ("response_relevancy", "succeeded"),
                ("context_precision", "skipped"),
                ("context_recall", "skipped"),
            ],
        )
        self.assertIn("reference answer", results[2].error_message or "")
        self.assertIn("reference answer", results[3].error_message or "")
        precision.assert_not_called()
        recall.assert_not_called()

    async def test_missing_answer_and_contexts_skip_without_provider_setup(
        self,
    ) -> None:
        """Explain unavailable inputs without initializing model providers."""
        execution = self.execution.model_copy(
            update={
                "user_input": " ",
                "response": None,
                "retrieved_contexts": [],
                "reference": "Reference answer",
            }
        )
        with patch.object(metrics_module, "llm_factory") as llm_factory:
            adapter = RagEvaluationMetricsAdapter(client=self.client)
            results = await adapter.score(execution)

        self.assertEqual(
            [row.status for row in results],
            ["skipped", "skipped", "skipped", "skipped"],
        )
        self.assertIn("response", results[0].error_message or "")
        self.assertIn("contexts", results[0].error_message or "")
        self.assertIn("question", results[1].error_message or "")
        self.assertIn("retrieved contexts", results[2].error_message or "")
        self.assertIn("retrieved contexts", results[3].error_message or "")
        llm_factory.assert_not_called()

    async def test_provider_error_fails_each_applicable_metric(self) -> None:
        """Record provider initialization failures on every scoreable metric."""
        with patch.object(
            metrics_module, "llm_factory", side_effect=RuntimeError("provider offline")
        ):
            adapter = RagEvaluationMetricsAdapter(client=self.client)
            results = await adapter.score(self.execution)

        self.assertEqual([row.status for row in results], ["failed"] * 4)
        self.assertTrue(
            all("provider offline" in (row.error_message or "") for row in results)
        )

    async def test_metric_exception_and_non_finite_scores_are_failures(self) -> None:
        """Keep metric exceptions and non-finite results distinct from scores."""
        with (
            patch.object(metrics_module, "llm_factory", return_value="llm"),
            patch.object(
                metrics_module,
                "ConfiguredOpenAIEmbeddings",
                return_value="embeddings",
            ),
            patch.object(metrics_module, "Faithfulness") as faithfulness,
            patch.object(metrics_module, "AnswerRelevancy") as relevancy,
            patch.object(metrics_module, "ContextPrecisionWithReference") as precision,
            patch.object(metrics_module, "ContextRecall") as recall,
        ):
            faithfulness.return_value.ascore = AsyncMock(
                side_effect=RuntimeError("judge error")
            )
            relevancy.return_value.ascore = AsyncMock(
                return_value=SimpleNamespace(value=float("nan"))
            )
            precision.return_value.ascore = AsyncMock(return_value=0.7)
            recall.return_value.ascore = AsyncMock(
                return_value=SimpleNamespace(value=0.6)
            )
            adapter = RagEvaluationMetricsAdapter(client=self.client)
            results = await adapter.score(self.execution)

        self.assertEqual(
            [row.status for row in results],
            ["failed", "failed", "succeeded", "succeeded"],
        )
        self.assertIsNone(results[0].numeric_value)
        self.assertIsNone(results[1].numeric_value)
        self.assertIn("judge error", results[0].error_message or "")
        self.assertIn("non-finite", results[1].error_message or "")


if __name__ == "__main__":
    unittest.main()
