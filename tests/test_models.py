import unittest
from unittest.mock import AsyncMock, patch

from src.models.chat_thread import ChatThreadModel
from src.models.rag_document import RagDocumentModel
from src.models.rag_evaluation_case import RagEvaluationCaseModel
from src.models.skill import SkillModel
from src.viewmodels.chat_threads import ChatThreadsViewModel


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_thread_model_delegates_repository_operations(self) -> None:
        """Delegate chat thread operations with their ownership scope."""
        repo = AsyncMock()
        model = ChatThreadModel()
        model.repo = repo

        self.assertIs(await model.list(user_id=8), repo.list.return_value)
        self.assertIs(await model.load(chat_id=4, user_id=8), repo.load.return_value)
        self.assertIs(await model.save("thread"), repo.save.return_value)
        self.assertIs(
            await model.delete(chat_id=4, user_id=8), repo.delete.return_value
        )

        repo.list.assert_awaited_once_with(8)
        repo.load.assert_awaited_once_with(4, 8)
        repo.save.assert_awaited_once_with("thread")
        repo.delete.assert_awaited_once_with(4, 8)

    async def test_rag_document_model_delegates_repository_operations(self) -> None:
        """Delegate document metadata and content operations with scope."""
        repo = AsyncMock()
        model = RagDocumentModel()
        model.repo = repo

        self.assertIs(
            await model.exists("Title", "file.pdf", "application/pdf"),
            repo.exists.return_value,
        )
        self.assertIs(await model.list(org_id=3), repo.list.return_value)
        self.assertIs(await model.load(rag_doc_id=4), repo.load.return_value)
        self.assertIs(
            await model.load_content(rag_doc_id=4, org_id=3),
            repo.load_content.return_value,
        )
        self.assertIs(await model.save("document"), repo.save.return_value)
        self.assertIs(
            await model.save_content(rag_doc_id=4, org_id=3, content=b"data"),
            repo.save_content.return_value,
        )
        self.assertIs(
            await model.delete(rag_doc_id=4, org_id=3), repo.delete.return_value
        )

        repo.exists.assert_awaited_once_with("Title", "file.pdf", "application/pdf")
        repo.list.assert_awaited_once_with(3)
        repo.load.assert_awaited_once_with(4)
        repo.load_content.assert_awaited_once_with(4, 3)
        repo.save.assert_awaited_once_with("document")
        repo.save_content.assert_awaited_once_with(4, 3, b"data")
        repo.delete.assert_awaited_once_with(4, 3)

    async def test_rag_evaluation_case_model_delegates_repository_operations(
        self,
    ) -> None:
        """Delegate evaluation case operations with organization scope."""
        repo = AsyncMock()
        model = RagEvaluationCaseModel()
        model.repo = repo

        self.assertIs(await model.list(org_id=3), repo.list.return_value)
        self.assertIs(
            await model.load(rag_eval_case_id=4, org_id=3), repo.load.return_value
        )
        self.assertIs(await model.save("case"), repo.save.return_value)
        self.assertIs(
            await model.delete(rag_eval_case_id=4, org_id=3), repo.delete.return_value
        )

        repo.list.assert_awaited_once_with(3)
        repo.load.assert_awaited_once_with(4, 3)
        repo.save.assert_awaited_once_with("case")
        repo.delete.assert_awaited_once_with(4, 3)

    async def test_skill_model_delegates_repository_operations(self) -> None:
        """Delegate skill operations with organization scope."""
        repo = AsyncMock()
        model = SkillModel()
        model.repo = repo

        self.assertIs(await model.list(org_id=3), repo.list.return_value)
        self.assertIs(
            await model.load(org_id=3, name="A skill"), repo.load.return_value
        )
        self.assertIs(await model.save("skill"), repo.save.return_value)
        await model.delete(skill_id=4, org_id=3)

        repo.list.assert_awaited_once_with(3)
        repo.load.assert_awaited_once_with(3, "A skill")
        repo.save.assert_awaited_once_with("skill")
        repo.delete.assert_awaited_once_with(4, 3)

    async def test_skill_model_propagates_repository_errors(self) -> None:
        """Propagate repository failures from model operations to callers."""
        repo = AsyncMock()
        repo.load.side_effect = RuntimeError("load failed")
        model = SkillModel()
        model.repo = repo

        with self.assertRaisesRegex(RuntimeError, "load failed"):
            await model.load(org_id=3, name="A skill")

        repo.load.assert_awaited_once_with(3, "A skill")

    async def test_chat_threads_viewmodel_uses_model_factory_alias(self) -> None:
        """Construct the chat model through the retained repository patch point."""
        model = AsyncMock()
        with (
            patch(
                "src.viewmodels.chat_threads.ChatThreadRepository",
                return_value=model,
            ) as model_factory,
            patch("src.viewmodels.chat_threads.get_user_id", return_value=8),
        ):
            view_model = ChatThreadsViewModel()
            await view_model.load()

        model_factory.assert_called_once_with()
        model.list.assert_awaited_once_with(8)
