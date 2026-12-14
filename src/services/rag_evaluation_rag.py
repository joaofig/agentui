import os
from dataclasses import dataclass

from beartype import beartype
from openai import AsyncOpenAI

from src.dtos.search_hit import SearchHit
from src.services.embeddings import get_async_openai_client
from src.services.rag_service import RagService

DEFAULT_CHAT_MODEL = "Qwen/Qwen3.8-27B"
RETRIEVAL_LIMIT = 5
GENERATION_PROMPT_VERSION = "direct-rag-grounded-v1"
INSUFFICIENT_EVIDENCE_ANSWER = (
    "Insufficient evidence: no relevant passages were retrieved from the "
    "organization's knowledge base."
)


@dataclass(frozen=True)
class RagEvaluationSource:
    """Position-aligned metadata for a passage retrieved during evaluation."""

    position: int
    chunk_id: int
    document_id: int
    title: str
    file_name: str
    page_ini: int
    page_end: int
    search_type: str
    score: float


@dataclass(frozen=True)
class DirectRagResult:
    """Answer and structured evidence from one direct-RAG execution."""

    answer: str
    contexts: list[str]
    sources: list[RagEvaluationSource]


class DirectRagAdapter:
    """Retrieve organization-scoped passages and answer from that evidence."""

    def __init__(
        self,
        rag_service: RagService | None = None,
        client: AsyncOpenAI | None = None,
        model: str | None = None,
    ) -> None:
        """Initialize the direct-RAG adapter.

        Args:
            rag_service: Retrieval service; a default service is created when omitted.
            client: OpenAI-compatible asynchronous client; the configured application
                client is used when omitted.
            model: Chat model identifier, defaulting to `AGENT_CHAT_MODEL` or the
                application's `ChatAgent` default.
        """
        self._rag_service = rag_service if rag_service is not None else RagService()
        self._client = client
        self._model = model or os.getenv("AGENT_CHAT_MODEL") or DEFAULT_CHAT_MODEL

    @property
    def configuration(self) -> dict[str, str | int]:
        """Return non-secret settings used by the direct-RAG adapter."""
        return {
            "answer_provider": "openai-compatible",
            "answer_model": self._model,
            "retrieval_limit": RETRIEVAL_LIMIT,
            "generation_prompt_version": GENERATION_PROMPT_VERSION,
        }

    @beartype
    async def run(self, question: str, org_id: int) -> DirectRagResult:
        """Run organization-scoped retrieval and evidence-grounded generation.

        Args:
            question: Evaluation case question.
            org_id: Organization whose knowledge base is searched.

        Returns:
            The generated answer, ordered passage texts, and aligned source metadata.
        """
        hits = await self._rag_service.search(
            org_id=org_id, query=question, limit=RETRIEVAL_LIMIT
        )
        contexts = [hit.content for hit in hits]
        sources = [self._source(position, hit) for position, hit in enumerate(hits, 1)]

        if not hits:
            return DirectRagResult(
                answer=INSUFFICIENT_EVIDENCE_ANSWER,
                contexts=[],
                sources=[],
            )

        client = self._client or get_async_openai_client()
        response = await client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Answer only using the provided retrieved passages. Do not use "
                        "prior knowledge. If the passages do not contain enough "
                        "evidence, "
                        "say so clearly and do not invent facts."
                    ),
                },
                {
                    "role": "user",
                    "content": self._build_user_prompt(question, contexts),
                },
            ],
        )
        answer = response.choices[0].message.content
        if answer is None or not answer.strip():
            raise ValueError("The answer generator returned an empty response.")

        return DirectRagResult(answer=answer, contexts=contexts, sources=sources)

    @staticmethod
    def _source(position: int, hit: SearchHit) -> RagEvaluationSource:
        return RagEvaluationSource(
            position=position,
            chunk_id=hit.chunk_id,
            document_id=hit.document_id,
            title=hit.title,
            file_name=hit.file_name,
            page_ini=hit.page_ini,
            page_end=hit.page_end,
            search_type=hit.search_type,
            score=hit.score,
        )

    @staticmethod
    def _build_user_prompt(question: str, contexts: list[str]) -> str:
        passages = "\n\n".join(
            f"[{position}]\n{context}"
            for position, context in enumerate(contexts, start=1)
        )
        return (
            f"Question:\n{question}\n\nRetrieved passages in ranked order:\n{passages}"
        )
