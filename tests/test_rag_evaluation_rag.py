import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from src.dtos.search_hit import SearchHit
from src.services.rag_evaluation_rag import (
    INSUFFICIENT_EVIDENCE_ANSWER,
    DirectRagAdapter,
)


class DirectRagAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_answer_and_ordered_search_hit_snapshot(self) -> None:
        """Preserve ranked passage text and aligned source metadata."""
        hits = [
            SearchHit(
                chunk_id=101,
                document_id=11,
                file_name="first.pdf",
                title="First source",
                page_ini=2,
                page_end=3,
                content=" First passage, unchanged. ",
                score=0.91,
                search_type="hybrid",
            ),
            SearchHit(
                chunk_id=202,
                document_id=22,
                file_name="second.docx",
                title="Second source",
                page_ini=4,
                page_end=4,
                content="Second passage.",
                score=0.72,
                search_type="keyword",
            ),
        ]
        search = AsyncMock(return_value=hits)
        rag_service = SimpleNamespace(search=search)
        client = AsyncMock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="  grounded answer  "))
            ]
        )
        adapter = DirectRagAdapter(
            rag_service=rag_service, client=client, model="evaluation-model"
        )

        result = await adapter.run(question="What happened?", org_id=42)

        search.assert_awaited_once_with(org_id=42, query="What happened?", limit=5)
        self.assertEqual(result.answer, "  grounded answer  ")
        self.assertEqual(
            result.contexts,
            [" First passage, unchanged. ", "Second passage."],
        )
        self.assertEqual(
            [
                (
                    source.position,
                    source.chunk_id,
                    source.document_id,
                    source.title,
                    source.file_name,
                    source.page_ini,
                    source.page_end,
                    source.search_type,
                    source.score,
                )
                for source in result.sources
            ],
            [
                (1, 101, 11, "First source", "first.pdf", 2, 3, "hybrid", 0.91),
                (2, 202, 22, "Second source", "second.docx", 4, 4, "keyword", 0.72),
            ],
        )
        client.chat.completions.create.assert_awaited_once()
        call = client.chat.completions.create.await_args.kwargs
        self.assertEqual(call["model"], "evaluation-model")
        self.assertIn("only", call["messages"][0]["content"].lower())
        user_prompt = call["messages"][1]["content"]
        self.assertLess(
            user_prompt.index(" First passage, unchanged. "),
            user_prompt.index("Second passage."),
        )

    async def test_empty_retrieval_returns_insufficient_evidence_without_generation(
        self,
    ) -> None:
        """Avoid generating unsupported answers when retrieval is empty."""
        search = AsyncMock(return_value=[])
        rag_service = SimpleNamespace(search=search)
        client = AsyncMock()
        adapter = DirectRagAdapter(rag_service=rag_service, client=client)

        result = await adapter.run(question="Unknown?", org_id=7)

        search.assert_awaited_once_with(org_id=7, query="Unknown?", limit=5)
        self.assertEqual(result.answer, INSUFFICIENT_EVIDENCE_ANSWER)
        self.assertEqual(result.contexts, [])
        self.assertEqual(result.sources, [])
        client.chat.completions.create.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
