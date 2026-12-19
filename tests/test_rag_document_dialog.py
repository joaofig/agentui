import unittest
from unittest.mock import AsyncMock, Mock, call, patch

from src.views.dialogs.rag_document_dialog import (
    DOCUMENT_CONTENT_TYPES,
    SUPPORTED_FILE_EXTENSIONS,
    RagDocumentDialog,
)


class RagDocumentDialogTests(unittest.TestCase):
    def test_supports_markdown_uploads_with_canonical_content_type(self) -> None:
        """Accept both common Markdown extensions as Markdown documents."""
        self.assertIn(".md", SUPPORTED_FILE_EXTENSIONS)
        self.assertIn(".markdown", SUPPORTED_FILE_EXTENSIONS)
        self.assertEqual(DOCUMENT_CONTENT_TYPES[".md"], "text/markdown")
        self.assertEqual(DOCUMENT_CONTENT_TYPES[".markdown"], "text/markdown")
        self.assertEqual(
            RagDocumentDialog._content_type_for_filename("Notes.MD"),
            "text/markdown",
        )
        self.assertEqual(
            RagDocumentDialog._content_type_for_filename("Notes.Markdown"),
            "text/markdown",
        )

    def test_supports_opendocument_uploads_with_canonical_content_types(self) -> None:
        """Accept Writer and Impress extensions with their canonical media types."""
        self.assertIn(".odt", SUPPORTED_FILE_EXTENSIONS)
        self.assertIn(".odp", SUPPORTED_FILE_EXTENSIONS)
        self.assertEqual(
            DOCUMENT_CONTENT_TYPES[".odt"], "application/vnd.oasis.opendocument.text"
        )
        self.assertEqual(
            DOCUMENT_CONTENT_TYPES[".odp"],
            "application/vnd.oasis.opendocument.presentation",
        )
        self.assertEqual(
            RagDocumentDialog._content_type_for_filename("Writer.ODT"),
            "application/vnd.oasis.opendocument.text",
        )
        self.assertEqual(
            RagDocumentDialog._content_type_for_filename("Slides.ODP"),
            "application/vnd.oasis.opendocument.presentation",
        )

    def test_supports_epub_uploads_with_canonical_content_type(self) -> None:
        """Accept EPUB extensions and assign the canonical upload media type."""
        self.assertIn(".epub", SUPPORTED_FILE_EXTENSIONS)
        self.assertEqual(DOCUMENT_CONTENT_TYPES[".epub"], "application/epub+zip")
        self.assertEqual(
            RagDocumentDialog._content_type_for_filename("A Book.EPUB"),
            "application/epub+zip",
        )


class RagDocumentDialogSaveTests(unittest.IsolatedAsyncioTestCase):
    def create_dialog(
        self, rag_doc_id: int = 0
    ) -> tuple[RagDocumentDialog, Mock, dict[str, object]]:
        """Create a dialog with valid fields and a mock view model."""
        values: dict[str, object] = {
            "rag_doc_id": rag_doc_id,
            "org_id": 1,
            "title": "A document",
            "language": "EN",
            "file_name": "document.pdf",
            "content_type": "application/pdf",
            "content": b"document bytes",
        }
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: values.get(name, default)
        vm.set.side_effect = lambda name, value: values.__setitem__(name, value)
        vm.call = AsyncMock()

        dialog = RagDocumentDialog.__new__(RagDocumentDialog)
        dialog.vm = vm
        dialog.dialog = Mock()
        return dialog, vm, values

    async def test_save_rejects_an_existing_new_document(self) -> None:
        """Do not save or close when the repository finds a duplicate."""
        dialog, vm, _ = self.create_dialog()
        vm.call.return_value = True

        with patch("src.views.dialogs.rag_document_dialog.ui.notify") as notify:
            await dialog.save()

        vm.call.assert_awaited_once_with(
            "exists",
            title="A document",
            file_name="document.pdf",
            content_type="application/pdf",
        )
        notify.assert_called_once_with(
            "A document with these details already exists.", type="negative"
        )
        dialog.dialog.submit.assert_not_called()

    async def test_save_submits_a_new_document_when_no_duplicate_exists(self) -> None:
        """Close with "save" for a new document when no duplicate exists.

        The calling view persists the document after the dialog closes.
        """
        dialog, vm, _ = self.create_dialog()
        vm.call.return_value = False

        with patch("src.views.dialogs.rag_document_dialog.ui.notify"):
            await dialog.save()

        self.assertEqual(
            vm.call.await_args_list,
            [
                call(
                    "exists",
                    title="A document",
                    file_name="document.pdf",
                    content_type="application/pdf",
                ),
            ],
        )
        dialog.dialog.submit.assert_called_once_with("save")

    async def test_save_skips_duplicate_lookup_for_existing_document(self) -> None:
        """Submit an existing document without checking for a duplicate."""
        dialog, vm, _ = self.create_dialog(rag_doc_id=12)

        with patch("src.views.dialogs.rag_document_dialog.ui.notify"):
            await dialog.save()

        vm.call.assert_not_awaited()
        dialog.dialog.submit.assert_called_once_with("save")

    async def test_save_keeps_dialog_open_when_duplicate_lookup_fails(self) -> None:
        """Report a lookup failure and leave the dialog open without saving."""
        dialog, vm, _ = self.create_dialog()
        vm.call.side_effect = RuntimeError("database unavailable")

        with patch("src.views.dialogs.rag_document_dialog.ui.notify") as notify:
            await dialog.save()

        vm.call.assert_awaited_once()
        notify.assert_called_once_with(
            "The document could not be saved: database unavailable", type="negative"
        )
        dialog.dialog.submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
