import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.viewmodels.chat import ChatViewModel
from src.views.thread_view import ChatThreadView


class ChatThreadExportViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_view_model(self) -> tuple[ChatViewModel, MagicMock, AsyncMock]:
        """Create a chat view model with a mocked agent and thread model.

        Returns:
            The view model, mocked chat agent, and mocked thread model.
        """
        agent = MagicMock()
        repository = AsyncMock()
        with (
            patch("src.viewmodels.chat.ChatAgent", return_value=agent),
            patch("src.viewmodels.chat.ChatThreadRepository", return_value=repository),
            patch.object(ChatViewModel, "subscribe"),
        ):
            view_model = ChatViewModel(MagicMock())
        return view_model, agent, repository

    async def test_export_action_uses_active_thread_and_current_user(self) -> None:
        """Export the active saved thread scoped to the current user."""
        view_model, agent, repository = self.make_view_model()
        agent.chat_id = 41
        repository.export_docx.return_value = b"docx-bytes"

        with patch("src.viewmodels.chat.get_user_id", return_value=8):
            result = await view_model._on_call("export_docx")

        self.assertEqual(result, b"docx-bytes")
        repository.export_docx.assert_awaited_once_with(41, 8)

    async def test_export_action_skips_unsaved_thread(self) -> None:
        """Do not query the model until the active thread has been saved."""
        view_model, agent, repository = self.make_view_model()
        agent.chat_id = 0

        result = await view_model._on_call("export_docx")

        self.assertIsNone(result)
        repository.export_docx.assert_not_awaited()


class ChatThreadExportViewTests(unittest.IsolatedAsyncioTestCase):
    def make_view(self) -> ChatThreadView:
        """Create a thread view without constructing NiceGUI elements."""
        view = object.__new__(ChatThreadView)
        view.vm = MagicMock()
        view.thread = MagicMock()
        view.thread_list = []
        return view

    def test_context_menu_is_recreated_when_thread_refreshes(self) -> None:
        """Attach the DOCX action whenever the thread content is rebuilt."""
        view = self.make_view()

        with patch("src.views.thread_view.ui") as ui:
            view._update_thread_list(MagicMock())
            view._update_thread_list(MagicMock())

        self.assertEqual(ui.context_menu.call_count, 2)
        self.assertEqual(ui.menu_item.call_count, 2)
        for menu_item_call in ui.menu_item.call_args_list:
            self.assertEqual(menu_item_call.args[0], "Save as DOCX")
            self.assertEqual(menu_item_call.kwargs["on_click"], view._export_docx)

    async def test_export_downloads_docx_bytes(self) -> None:
        """Start a browser download when the view model returns a document."""
        view = self.make_view()
        view.vm.call = AsyncMock(return_value=b"docx-bytes")

        with patch("src.views.thread_view.ui") as ui:
            await view._export_docx()

        view.vm.call.assert_awaited_once_with("export_docx")
        ui.download.assert_called_once_with(
            b"docx-bytes",
            "chat-thread.docx",
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        ui.notify.assert_not_called()

    async def test_export_without_available_thread_does_not_download(self) -> None:
        """Explain an unavailable export without initiating a download."""
        view = self.make_view()
        view.vm.call = AsyncMock(return_value=None)

        with patch("src.views.thread_view.ui") as ui:
            await view._export_docx()

        ui.download.assert_not_called()
        ui.notify.assert_called_once()

    async def test_export_failure_does_not_download(self) -> None:
        """Report model errors without trying to download an invalid file."""
        view = self.make_view()
        view.vm.call = AsyncMock(side_effect=RuntimeError("export failed"))

        with patch("src.views.thread_view.ui") as ui:
            await view._export_docx()

        ui.download.assert_not_called()
        ui.notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
