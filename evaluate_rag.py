import argparse
import asyncio
import math
import os
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from loguru import logger
from openai import AsyncOpenAI
from ragas.embeddings import embedding_factory
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
    Faithfulness,
)

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.dtos.search_hit import SearchHit
from src.repositories.postgres.pool import PostgresPool
from src.repositories.postgres.rag_evaluation_case import (
    RagEvaluationCaseRepository,
)
from src.repositories.postgres.rag_evaluation_execution import (
    RagEvaluationExecutionRepository,
)
from src.repositories.postgres.rag_evaluation_metric import (
    RagEvaluationMetricRepository,
)
from src.services.embeddings import (
    DEFAULT_EMBED_MODEL,
    get_async_openai_client,
)
from src.services.rag_service import RagService

DEFAULT_ORG_ID = 1
TOP_K = 5
CREATED_BY = "bulk_rag_evaluation"
METRIC_NAMES = (
    "faithfulness",
    "answer_relevancy",
    "context_precision",
    "context_recall",
)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for a bulk RAG evaluation run.

    Returns:
        A parser accepting an optional organization ID.
    """
    parser = argparse.ArgumentParser(
        description="Run all RAG evaluation cases for one organization."
    )
    parser.add_argument(
        "--org-id",
        type=int,
        default=DEFAULT_ORG_ID,
        help=f"Organization ID to evaluate (default: {DEFAULT_ORG_ID}).",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Optional argument sequence; defaults to the process arguments.

    Returns:
        Parsed command-line options.
    """
    return build_parser().parse_args(argv)


def configure_logging(log_file: Path = Path("rag_evaluation.log")) -> None:
    """Send Loguru output to standard output and an append-only log file.

    Args:
        log_file: File receiving the same log messages as standard output.
    """
    logger.remove()
    log_format = "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level} | {message}"
    logger.add(sys.stdout, format=log_format, level="INFO")
    logger.add(log_file, format=log_format, level="INFO", mode="a")


def _chat_model() -> str:
    """Return the configured chat model, matching the application default."""
    return os.getenv("AGENT_CHAT_MODEL") or "Qwen/Qwen3.8-27B"


def create_metric_scorers(client: AsyncOpenAI) -> dict[str, Any]:
    """Create RAGAS scorers using the configured OpenAI-compatible services.

    Args:
        client: Shared asynchronous OpenAI-compatible client.

    Returns:
        Scorers for faithfulness, answer relevancy, context precision, and recall.
    """
    evaluator_llm = llm_factory(_chat_model(), client=client)
    evaluator_embeddings = embedding_factory(
        provider="openai",
        model=DEFAULT_EMBED_MODEL,
        client=client,
    )
    return {
        "faithfulness": Faithfulness(llm=evaluator_llm),
        "answer_relevancy": AnswerRelevancy(
            llm=evaluator_llm,
            embeddings=evaluator_embeddings,
        ),
        "context_precision": ContextPrecision(llm=evaluator_llm),
        "context_recall": ContextRecall(llm=evaluator_llm),
    }


async def generate_answer(
    client: AsyncOpenAI,
    question: str,
    contexts: list[str],
    model: str | None = None,
) -> str:
    """Generate an answer grounded in the passages retrieved for a test case.

    Args:
        client: Asynchronous OpenAI-compatible client.
        question: Evaluation case input.
        contexts: Retrieved passages, in ranking order.
        model: Optional chat model override.

    Returns:
        The generated answer text.

    Raises:
        ValueError: If the provider returns no answer text.
    """
    context_text = "\n\n".join(
        f"[{index}] {context}" for index, context in enumerate(contexts, start=1)
    )
    if not context_text:
        context_text = "No passages were retrieved."

    completion = await client.chat.completions.create(
        model=model or _chat_model(),
        messages=[
            {
                "role": "system",
                "content": (
                    "Answer the user's question using only the supplied retrieved "
                    "passages. If they do not contain enough information, say so "
                    "clearly and do not invent facts."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Question:\n{question}\n\nRetrieved passages:\n{context_text}"
                ),
            },
        ],
        temperature=0,
    )
    answer = completion.choices[0].message.content
    if not answer or not answer.strip():
        raise ValueError("The chat model returned an empty answer.")
    return answer.strip()


def _retrieval_metadata(hit: SearchHit) -> dict[str, Any]:
    """Convert a retrieval hit to JSON-compatible evaluation metadata."""
    return {
        "chunk_id": hit.chunk_id,
        "document_id": hit.document_id,
        "file_name": hit.file_name,
        "title": hit.title,
        "page_ini": hit.page_ini,
        "page_end": hit.page_end,
        "ordinal": hit.ordinal,
        "score": hit.score,
        "search_type": hit.search_type,
        "metadata": hit.metadata,
    }


def _metric_skip_reason(
    metric_name: str,
    reference: str | None,
    retrieved_contexts: list[str],
) -> str | None:
    """Explain why a metric cannot be computed from this case's available data."""
    if (
        metric_name in {"faithfulness", "context_precision", "context_recall"}
        and not retrieved_contexts
    ):
        return "No retrieved passages are available."
    if metric_name in {"context_precision", "context_recall"} and not (
        reference and reference.strip()
    ):
        return "The evaluation case has no reference answer."
    return None


def _error_message(error: Exception) -> str:
    """Return a bounded error string suitable for persistence and logging."""
    message = str(error).strip() or type(error).__name__
    return message[:2000]


async def score_and_persist_metrics(
    case: RagEvaluationCaseDTO,
    execution: RagEvaluationExecutionDTO,
    org_id: int,
    scorers: dict[str, Any],
    metric_repository: RagEvaluationMetricRepository,
    pipeline_error: str | None = None,
) -> bool:
    """Score eligible metrics and persist a success, failure, or skip per metric.

    Args:
        case: Evaluation case being scored.
        execution: Persisted execution receiving these metric rows.
        org_id: Organization owning the evaluation case.
        scorers: RAGAS scorers keyed by metric name.
        metric_repository: Repository that stores execution metrics.
        pipeline_error: Optional retrieval or generation failure to record.

    Returns:
        True when every metric was stored and none failed; skipped metrics count
        as expected outcomes.
    """
    retrieved_contexts = execution.retrieved_contexts or []
    all_succeeded = True
    if pipeline_error:
        all_succeeded = False

    for metric_name in METRIC_NAMES:
        numeric_value: float | None = None
        details: dict[str, Any] = {}
        error_message: str | None = None

        if pipeline_error:
            status = "failed"
            error_message = pipeline_error
        else:
            skip_reason = _metric_skip_reason(
                metric_name,
                execution.reference,
                retrieved_contexts,
            )
            if skip_reason:
                status = "skipped"
                error_message = skip_reason
            else:
                try:
                    score = await scorers[metric_name].ascore(
                        **_metric_arguments(metric_name, case, execution)
                    )
                    numeric_value = float(score.value)
                    if not math.isfinite(numeric_value):
                        raise ValueError("RAGAS returned a non-finite score.")
                    if score.reason:
                        details["reason"] = str(score.reason)
                    status = "succeeded"
                except Exception as exc:  # noqa: BLE001 - persist per-metric errors
                    status = "failed"
                    error_message = _error_message(exc)
                    all_succeeded = False

        metric = RagEvaluationMetricDTO(
            rag_eval_execution_id=execution.rag_eval_execution_id,
            metric_name=metric_name,
            status=status,
            numeric_value=numeric_value,
            details=details,
            error_message=error_message,
            created_by=CREATED_BY,
        )
        try:
            await metric_repository.save(
                metric,
                rag_eval_case_id=case.rag_eval_case_id,
                org_id=org_id,
            )
        except Exception as exc:  # noqa: BLE001 - continue storing other metrics
            logger.error(
                "Could not persist metric {} for execution {}: {}",
                metric_name,
                execution.rag_eval_execution_id,
                _error_message(exc),
            )
            all_succeeded = False
            continue

        logger.info(
            "Case {} metric {}: {}{}",
            case.rag_eval_case_id,
            metric_name,
            status,
            f" ({numeric_value:.4f})" if numeric_value is not None else "",
        )
    return all_succeeded


def _metric_arguments(
    metric_name: str,
    case: RagEvaluationCaseDTO,
    execution: RagEvaluationExecutionDTO,
) -> dict[str, Any]:
    """Build the inputs required by one RAGAS collection metric."""
    retrieved_contexts = execution.retrieved_contexts or []
    if metric_name == "faithfulness":
        return {
            "user_input": case.user_input,
            "response": execution.response,
            "retrieved_contexts": retrieved_contexts,
        }
    if metric_name == "answer_relevancy":
        return {"user_input": case.user_input, "response": execution.response}
    if metric_name in {"context_precision", "context_recall"}:
        return {
            "user_input": case.user_input,
            "reference": execution.reference,
            "retrieved_contexts": retrieved_contexts,
        }
    raise ValueError(f"Unknown RAGAS metric: {metric_name}")


async def evaluate_case(
    case: RagEvaluationCaseDTO,
    org_id: int,
    rag_service: RagService,
    client: AsyncOpenAI,
    scorers: dict[str, Any],
    execution_repository: RagEvaluationExecutionRepository,
    metric_repository: RagEvaluationMetricRepository,
) -> bool:
    """Run retrieval, answer generation, scoring, and persistence for one case.

    Args:
        case: Organization-owned evaluation case to execute.
        org_id: Organization that must own the case.
        rag_service: Service used to retrieve knowledge-base passages.
        client: OpenAI-compatible client used to generate the answer.
        scorers: RAGAS scorers keyed by metric name.
        execution_repository: Repository that stores execution snapshots.
        metric_repository: Repository that stores evaluation metrics.

    Returns:
        True when the execution and all eligible metrics completed successfully.
    """
    started_on = datetime.now().astimezone()
    execution = RagEvaluationExecutionDTO(
        rag_eval_case_id=case.rag_eval_case_id,
        user_input=case.user_input,
        reference=case.reference,
        reference_contexts=case.reference_contexts,
        retrieved_contexts=[],
        retrieval_metadata=[],
        configuration={
            "model": _chat_model(),
            "embedding_model": DEFAULT_EMBED_MODEL,
            "top_k": TOP_K,
            "metrics": list(METRIC_NAMES),
        },
        status="running",
        started_on=started_on,
        created_on=started_on,
        created_by=CREATED_BY,
        updated_on=started_on,
        updated_by=CREATED_BY,
    )
    saved_execution = await execution_repository.save(execution, org_id=org_id)
    execution.rag_eval_execution_id = saved_execution["rag_eval_execution_id"]

    try:
        hits = await rag_service.search(org_id, case.user_input, limit=TOP_K)
        usable_hits = [hit for hit in hits if hit.content.strip()]
        execution.retrieved_contexts = [hit.content for hit in usable_hits]
        execution.retrieval_metadata = [_retrieval_metadata(hit) for hit in usable_hits]
        execution.response = await generate_answer(
            client,
            case.user_input,
            execution.retrieved_contexts,
        )
        execution.status = "completed"
        execution.finished_on = datetime.now().astimezone()
        execution.updated_on = execution.finished_on
        await execution_repository.save(execution, org_id=org_id)
    except Exception as exc:  # noqa: BLE001 - retain failures and continue bulk run
        error_message = _error_message(exc)
        execution.status = "failed"
        execution.error_message = error_message
        execution.finished_on = datetime.now().astimezone()
        execution.updated_on = execution.finished_on
        await execution_repository.save(execution, org_id=org_id)
        logger.error(
            "Case {} retrieval or answer generation failed: {}",
            case.rag_eval_case_id,
            error_message,
        )
        await score_and_persist_metrics(
            case,
            execution,
            org_id,
            scorers,
            metric_repository,
            pipeline_error=error_message,
        )
        return False

    logger.info(
        "Case {} completed with {} retrieved passage(s).",
        case.rag_eval_case_id,
        len(execution.retrieved_contexts or []),
    )
    return await score_and_persist_metrics(
        case,
        execution,
        org_id,
        scorers,
        metric_repository,
    )


async def run_evaluations(org_id: int = DEFAULT_ORG_ID) -> bool:
    """Evaluate every case in an organization using the shared app infrastructure.

    Args:
        org_id: Organization whose evaluation cases should be processed.

    Returns:
        True when every case was processed and no metric or persistence failed.
    """
    pool = PostgresPool()
    await pool.open()
    client: AsyncOpenAI | None = None
    try:
        client = get_async_openai_client()
        case_repository = RagEvaluationCaseRepository()
        execution_repository = RagEvaluationExecutionRepository()
        metric_repository = RagEvaluationMetricRepository()
        cases = await case_repository.list(org_id)
        logger.info(
            "Starting RAG evaluations for organization {} ({} cases).",
            org_id,
            len(cases),
        )
        rag_service = RagService()
        scorers = create_metric_scorers(client)
        all_succeeded = True

        for case in cases:
            try:
                case_succeeded = await evaluate_case(
                    case,
                    org_id,
                    rag_service,
                    client,
                    scorers,
                    execution_repository,
                    metric_repository,
                )
            except Exception as exc:  # noqa: BLE001 - continue with remaining cases
                logger.error(
                    "Case {} could not be processed: {}",
                    case.rag_eval_case_id,
                    _error_message(exc),
                )
                case_succeeded = False
            all_succeeded = case_succeeded and all_succeeded

        logger.info(
            "Finished RAG evaluations for organization {}: {}.",
            org_id,
            "success" if all_succeeded else "completed with failures",
        )
        return all_succeeded
    finally:
        if client is not None:
            await client.close()
        await pool.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the bulk evaluation CLI and return a process exit code.

    Args:
        argv: Optional command-line arguments, primarily for unit testing.

    Returns:
        Zero on success, otherwise one.
    """
    args = parse_args(argv)
    load_dotenv()
    configure_logging()
    try:
        return 0 if asyncio.run(run_evaluations(args.org_id)) else 1
    except Exception as exc:  # noqa: BLE001 - report setup and run failures
        logger.error("Bulk RAG evaluation failed: {}", _error_message(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
