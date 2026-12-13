import io
import threading
import unittest
from unittest.mock import AsyncMock, patch

from docx import Document
from haystack.dataclasses import ChatMessage

from src.dtos.chat_thread import ChatThreadDTO
from src.models.chat_thread import ChatThreadModel
from src.services.chat_thread_docx import create_chat_thread_docx


class ChatThreadDocxServiceTests(unittest.TestCase):
    def test_renders_task_list_checkboxes(self) -> None:
        """Render checked and unchecked task-list markers as text."""
        thread = ChatThreadDTO(
            chat_id=8,
            user_id=3,
            title="Tasks",
            content=[ChatMessage.from_user("- [x] completed\n- [ ] pending").to_dict()],
        )

        document = Document(io.BytesIO(create_chat_thread_docx(thread)))
        rendered_text = " ".join(
            " ".join(paragraph.text.split()) for paragraph in document.paragraphs
        )

        self.assertIn("☑ completed", rendered_text)
        self.assertIn("☐ pending", rendered_text)

    def test_renders_thread_messages_and_markdown_formatting(self) -> None:
        """Render visible conversation messages and common Markdown features."""
        thread = ChatThreadDTO(
            chat_id=7,
            user_id=3,
            title="Research notes",
            content=[
                ChatMessage.from_system("Do not export the system prompt.").to_dict(),
                ChatMessage.from_user(
                    "## Question\n\n"
                    "A **bold** and *italic* [link](https://example.com).\n\n"
                    "- first item\n\n"
                    "```python\nprint('hello')\n```\n\n"
                    "| Key | Value |\n| --- | --- |\n| A | B |"
                ).to_dict(),
                ChatMessage.from_assistant("Here is **the answer**.").to_dict(),
            ],
        )

        document = Document(io.BytesIO(create_chat_thread_docx(thread)))
        paragraphs = document.paragraphs
        paragraph_texts = [paragraph.text for paragraph in paragraphs]

        self.assertEqual(paragraph_texts[0], "Research notes")
        self.assertLess(
            paragraph_texts.index("You"), paragraph_texts.index("Assistant")
        )
        self.assertLess(
            paragraph_texts.index("first item"), paragraph_texts.index("Assistant")
        )
        self.assertNotIn("Do not export the system prompt.", "\n".join(paragraph_texts))
        self.assertIn("print('hello')", paragraph_texts)
        self.assertIn("Here is the answer.", paragraph_texts)

        formatted_paragraph = next(
            paragraph for paragraph in paragraphs if paragraph.text.startswith("A ")
        )
        self.assertTrue(any(run.bold for run in formatted_paragraph.runs))
        self.assertTrue(any(run.italic for run in formatted_paragraph.runs))
        hyperlink_targets = [
            relationship.target_ref
            for relationship in document.part.rels.values()
            if relationship.reltype.endswith("/hyperlink")
        ]
        self.assertIn("https://example.com", hyperlink_targets)
        self.assertEqual(
            [cell.text for row in document.tables[0].rows for cell in row.cells],
            ["Key", "Value", "A", "B"],
        )

    def test_renders_empty_thread_without_a_title(self) -> None:
        """Create a valid document for an empty thread without a title."""
        document_bytes = create_chat_thread_docx(
            ChatThreadDTO(chat_id=12, user_id=3, content=None)
        )

        document = Document(io.BytesIO(document_bytes))

        self.assertTrue(document_bytes.startswith(b"PK"))
        self.assertEqual(document.paragraphs[0].text, "Chat thread 12")


class ChatThreadModelDocxTests(unittest.IsolatedAsyncioTestCase):
    async def test_export_loads_owned_thread_and_renders_in_worker_thread(self) -> None:
        """Load with the requested owner and render outside the event loop."""
        repo = AsyncMock()
        repo.load.return_value = ChatThreadDTO(chat_id=5, user_id=9)
        model = ChatThreadModel()
        model.repo = repo
        event_loop_thread = threading.get_ident()
        rendering_threads: list[int] = []
        rendered_threads: list[ChatThreadDTO] = []

        def render(thread: ChatThreadDTO) -> bytes:
            rendering_threads.append(threading.get_ident())
            rendered_threads.append(thread)
            return b"docx-bytes"

        with patch(
            "src.models.chat_thread.create_chat_thread_docx", side_effect=render
        ):
            document_bytes = await model.export_docx(chat_id=5, user_id=9)

        self.assertEqual(document_bytes, b"docx-bytes")
        self.assertNotEqual(rendering_threads[0], event_loop_thread)
        self.assertEqual(rendered_threads[0], repo.load.return_value)
        repo.load.assert_awaited_once_with(5, 9)

    async def test_export_returns_none_when_thread_is_not_accessible(self) -> None:
        """Return None when the ownership-scoped lookup finds no thread."""
        repo = AsyncMock()
        repo.load.return_value = None
        model = ChatThreadModel()
        model.repo = repo

        with patch("src.models.chat_thread.create_chat_thread_docx") as render:
            result = await model.export_docx(chat_id=5, user_id=9)

        self.assertIsNone(result)
        render.assert_not_called()
        repo.load.assert_awaited_once_with(5, 9)

    async def test_export_propagates_repository_errors(self) -> None:
        """Propagate database errors rather than returning an invalid document."""
        repo = AsyncMock()
        repo.load.side_effect = RuntimeError("database unavailable")
        model = ChatThreadModel()
        model.repo = repo

        with self.assertRaisesRegex(RuntimeError, "database unavailable"):
            await model.export_docx(chat_id=5, user_id=9)

        repo.load.assert_awaited_once_with(5, 9)
