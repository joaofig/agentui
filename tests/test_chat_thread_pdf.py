import unittest

import pymupdf
from haystack.dataclasses import ChatMessage

from src.dtos.chat_thread import ChatThreadDTO
from src.services.chat_thread_pdf import create_chat_thread_pdf


class ChatThreadPdfServiceTests(unittest.TestCase):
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
                ChatMessage.from_user("  \n").to_dict(),
            ],
        )

        document_bytes = create_chat_thread_pdf(thread)
        with pymupdf.open(stream=document_bytes, filetype="pdf") as document:
            text = "\n".join(page.get_text() for page in document)
            links = [link for page in document for link in page.get_links()]

        self.assertIn("Research notes", text)
        self.assertLess(text.index("You"), text.index("Assistant"))
        self.assertLess(text.index("item"), text.index("Assistant"))
        self.assertNotIn("Do not export the system prompt.", text)
        self.assertIn("item", text)
        self.assertIn("print('hello')", text)
        self.assertIn("Here is the answer.", text)
        for cell_text in ("Key", "Value", "A", "B"):
            self.assertIn(cell_text, text)
        self.assertTrue(any(link.get("uri") == "https://example.com" for link in links))

    def test_renders_fallback_title_for_empty_thread(self) -> None:
        """Create a valid single-page PDF for an empty thread without a title."""
        document_bytes = create_chat_thread_pdf(
            ChatThreadDTO(chat_id=12, user_id=3, title="  ", content=None)
        )

        with pymupdf.open(stream=document_bytes, filetype="pdf") as document:
            self.assertGreaterEqual(document.page_count, 1)
            self.assertIn("Chat thread 12", document[0].get_text())
            self.assertEqual(document.metadata["title"], "Chat thread 12")

    def test_renders_image_alt_text_and_task_markers_without_loading_images(
        self,
    ) -> None:
        """Represent image and checkbox content as visible text only."""
        thread = ChatThreadDTO(
            chat_id=1,
            user_id=3,
            title="Tasks",
            content=[
                ChatMessage.from_user(
                    "![Diagram](https://example.com/image.png)\n\n"
                    "- [x] completed\n- [ ] pending"
                ).to_dict()
            ],
        )

        with pymupdf.open(
            stream=create_chat_thread_pdf(thread), filetype="pdf"
        ) as document:
            text = "\n".join(page.get_text() for page in document)

            self.assertEqual(sum(len(page.get_images()) for page in document), 0)

        self.assertIn("Diagram", text)
        self.assertIn("☑", text)
        self.assertIn("☐", text)
        self.assertIn("completed", text)
        self.assertIn("pending", text)

    def test_escapes_title_and_preserves_unicode_message_text(self) -> None:
        """Keep markup-like title text literal and retain Unicode conversation text."""
        title = "<Research & notes> 世界"
        thread = ChatThreadDTO(
            chat_id=2,
            user_id=3,
            title=title,
            content=[
                ChatMessage.from_user("5 < 7 & 8 > 3; café, 東京, and naïve.").to_dict()
            ],
        )

        with pymupdf.open(
            stream=create_chat_thread_pdf(thread), filetype="pdf"
        ) as document:
            text = "\n".join(page.get_text() for page in document)
            links = [link for page in document for link in page.get_links()]

        self.assertIn(title, text)
        self.assertIn("5 < 7 & 8 > 3", text)
        self.assertIn("café", text)
        self.assertIn("東京", text)
        self.assertIn("naïve", text)
        self.assertEqual(links, [])

    def test_paginates_long_threads_without_truncating_the_end(self) -> None:
        """Paginate a long conversation and retain its final paragraph."""
        message = "\n\n".join(
            f"Paragraph {index}: This is a sentence to fill the page with content."
            for index in range(160)
        )
        thread = ChatThreadDTO(
            chat_id=4,
            user_id=3,
            title="Long thread",
            content=[ChatMessage.from_user(message).to_dict()],
        )

        with pymupdf.open(
            stream=create_chat_thread_pdf(thread), filetype="pdf"
        ) as document:
            text = "\n".join(page.get_text() for page in document)
            self.assertGreater(document.page_count, 1)

        self.assertIn("Paragraph 159", text)
