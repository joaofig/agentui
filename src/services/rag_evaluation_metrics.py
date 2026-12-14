import math
import os
import re
from importlib.metadata import version
from typing import Any

from beartype import beartype
from openai import AsyncOpenAI
from ragas.embeddings import OpenAIEmbeddings
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecisionWithReference,
    ContextRecall,
    Faithfulness,
)

from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.services.embeddings import (
    DEFAULT_EMBED_DIM,
    DEFAULT_EMBED_MODEL,
    get_async_openai_client,
)

DEFAULT_CHAT_MODEL = "Qwen/Qwen3.8-27B"
RAGAS_VERSION = version("ragas")
METRIC_NAMES = (
    "faithfulness",
    "response_relevancy",
    "context_precision",
    "context_recall",
)


class ConfiguredOpenAIEmbeddings(OpenAIEmbeddings):
    """Use configured OpenAI-compatible embedding settings with RAGAs metrics."""

    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        dimensions: int,
    ) -> None:
        """Initialize an asynchronous RAGAs OpenAI embedding adapter.

        Args:
            client: OpenAI-compatible client configured by the application.
            model: Embedding model identifier.
            dimensions: Configured embedding dimension, used when supported.
        """
        super().__init__(client=client, model=model)
        self._dimensions = dimensions

    def embed_text(self, text: str, **kwargs: Any) -> list[float]:
        """Embed one text, falling back when dimensions are unsupported.

        Args:
            text: Text to embed.
            **kwargs: Additional OpenAI embedding request options.

        Returns:
            The embedding vector for the text.
        """
        kwargs.setdefault("dimensions", self._dimensions)
        try:
            return super().embed_text(text, **kwargs)
        except Exception:
            kwargs.pop("dimensions", None)
            return super().embed_text(text, **kwargs)

    async def aembed_text(self, text: str, **kwargs: Any) -> list[float]:
        """Asynchronously embed one text using the configured dimensions.

        Args:
            text: Text to embed.
            **kwargs: Additional OpenAI embedding request options.

        Returns:
            The embedding vector for the text.
        """
        kwargs.setdefault("dimensions", self._dimensions)
        try:
            return await super().aembed_text(text, **kwargs)
        except Exception:
            kwargs.pop("dimensions", None)
            return await super().aembed_text(text, **kwargs)

    def embed_texts(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        """Embed multiple texts with configured dimensions.

        Args:
            texts: Texts to embed.
            **kwargs: Additional OpenAI embedding request options.

        Returns:
            Embedding vectors in input order.
        """
        kwargs.setdefault("dimensions", self._dimensions)
        try:
            return super().embed_texts(texts, **kwargs)
        except Exception:
            kwargs.pop("dimensions", None)
            return super().embed_texts(texts, **kwargs)

    async def aembed_texts(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        """Asynchronously embed multiple texts with configured dimensions.

        Args:
            texts: Texts to embed.
            **kwargs: Additional OpenAI embedding request options.

        Returns:
            Embedding vectors in input order.
        """
        kwargs.setdefault("dimensions", self._dimensions)
        try:
            return await super().aembed_texts(texts, **kwargs)
        except Exception:
            kwargs.pop("dimensions", None)
            return await super().aembed_texts(texts, **kwargs)


class RagEvaluationMetricsAdapter:
    """Score an execution snapshot with RAGAs collection metrics."""

    def __init__(
        self,
        client: AsyncOpenAI | None = None,
        model: str | None = None,
        embedding_model: str | None = None,
        embedding_dimensions: int | None = None,
    ) -> None:
        """Initialize the metric adapter with the application's provider settings.

        Args:
            client: OpenAI-compatible asynchronous client; created from application
                settings when omitted.
            model: Judge model identifier; defaults to `AGENT_CHAT_MODEL` or the
                application's `ChatAgent` default.
            embedding_model: Embedding model identifier from application settings.
            embedding_dimensions: Configured embedding vector dimension.
        """
        self._client = client
        self._model = model or os.getenv("AGENT_CHAT_MODEL") or DEFAULT_CHAT_MODEL
        self._embedding_model = embedding_model or DEFAULT_EMBED_MODEL
        self._embedding_dimensions = (
            embedding_dimensions
            if embedding_dimensions is not None
            else DEFAULT_EMBED_DIM
        )
        self._llm: Any = None
        self._embeddings: ConfiguredOpenAIEmbeddings | None = None

    @property
    def configuration(self) -> dict[str, Any]:
        """Return non-secret model and metric settings for the execution snapshot."""
        return {
            "judge_provider": "openai-compatible",
            "judge_model": self._model,
            "embedding_provider": "openai-compatible",
            "embedding_model": self._embedding_model,
            "embedding_dimensions": self._embedding_dimensions,
            "metrics": list(METRIC_NAMES),
            "ragas_version": RAGAS_VERSION,
        }

    @beartype
    async def score(
        self, execution: RagEvaluationExecutionDTO
    ) -> list[RagEvaluationMetricDTO]:
        """Evaluate each configured metric against an execution snapshot.

        Args:
            execution: Persisted question, answer, contexts, and reference snapshot.

        Returns:
            One succeeded, failed, or skipped result for each configured metric.
        """
        contexts = execution.retrieved_contexts or []
        has_contexts = any(context.strip() for context in contexts)
        question_available = bool(execution.user_input.strip())
        response_available = bool(execution.response and execution.response.strip())
        reference_available = bool(execution.reference and execution.reference.strip())

        prerequisites = {
            "faithfulness": self._missing(
                ("response", response_available),
                ("retrieved contexts", has_contexts),
            ),
            "response_relevancy": self._missing(
                ("question", question_available),
                ("response", response_available),
            ),
            "context_precision": self._missing(
                ("question", question_available),
                ("retrieved contexts", has_contexts),
                ("reference answer", reference_available),
            ),
            "context_recall": self._missing(
                ("question", question_available),
                ("retrieved contexts", has_contexts),
                ("reference answer", reference_available),
            ),
        }
        outcomes: list[RagEvaluationMetricDTO] = []

        for metric_name in METRIC_NAMES:
            missing = prerequisites[metric_name]
            if missing:
                outcomes.append(self._skipped(execution, metric_name, missing))
                continue

            try:
                llm = self._get_llm()
                if metric_name == "faithfulness":
                    metric = Faithfulness(llm=llm)
                    result = await metric.ascore(
                        user_input=execution.user_input,
                        response=execution.response,
                        retrieved_contexts=contexts,
                    )
                elif metric_name == "response_relevancy":
                    metric = AnswerRelevancy(
                        llm=llm,
                        embeddings=self._get_embeddings(),
                    )
                    result = await metric.ascore(
                        user_input=execution.user_input,
                        response=execution.response,
                    )
                elif metric_name == "context_precision":
                    metric = ContextPrecisionWithReference(llm=llm)
                    result = await metric.ascore(
                        user_input=execution.user_input,
                        reference=execution.reference,
                        retrieved_contexts=contexts,
                    )
                else:
                    metric = ContextRecall(llm=llm)
                    result = await metric.ascore(
                        user_input=execution.user_input,
                        retrieved_contexts=contexts,
                        reference=execution.reference,
                    )

                score = float(getattr(result, "value", result))
                if not math.isfinite(score):
                    raise ValueError("RAGAs returned a non-finite numeric score.")
                outcomes.append(
                    RagEvaluationMetricDTO(
                        rag_eval_execution_id=execution.rag_eval_execution_id,
                        metric_name=metric_name,
                        status="succeeded",
                        numeric_value=score,
                    )
                )
            except Exception as error:
                outcomes.append(self._failed(execution, metric_name, error))

        return outcomes

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = get_async_openai_client()
        return self._client

    def _get_llm(self) -> Any:
        if self._llm is None:
            self._llm = llm_factory(
                self._model,
                provider="openai",
                client=self._get_client(),
            )
        return self._llm

    def _get_embeddings(self) -> ConfiguredOpenAIEmbeddings:
        if self._embeddings is None:
            self._embeddings = ConfiguredOpenAIEmbeddings(
                client=self._get_client(),
                model=self._embedding_model,
                dimensions=self._embedding_dimensions,
            )
        return self._embeddings

    @staticmethod
    def _missing(*requirements: tuple[str, bool]) -> list[str]:
        return [name for name, available in requirements if not available]

    @staticmethod
    def _skipped(
        execution: RagEvaluationExecutionDTO,
        metric_name: str,
        missing: list[str],
    ) -> RagEvaluationMetricDTO:
        reasons = "; ".join(
            f"{name} {'are' if name.endswith('contexts') else 'is'} unavailable"
            for name in missing
        )
        return RagEvaluationMetricDTO(
            rag_eval_execution_id=execution.rag_eval_execution_id,
            metric_name=metric_name,
            status="skipped",
            error_message=f"Skipped because {reasons}.",
        )

    @classmethod
    def _failed(
        cls,
        execution: RagEvaluationExecutionDTO,
        metric_name: str,
        error: Exception,
    ) -> RagEvaluationMetricDTO:
        return RagEvaluationMetricDTO(
            rag_eval_execution_id=execution.rag_eval_execution_id,
            metric_name=metric_name,
            status="failed",
            error_message=cls._sanitize_error(error),
        )

    @staticmethod
    def _sanitize_error(error: Exception) -> str:
        message = str(error)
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
        return f"{type(error).__name__}: {message or 'No further details.'}"
