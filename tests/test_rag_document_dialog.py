import unittest

from src.views.dialogs.rag_document_dialog import (
    DOCUMENT_CONTENT_TYPES,
    SUPPORTED_FILE_EXTENSIONS,
    RagDocumentDialog,
)


class RagDocumentDialogTests(unittest.TestCase):
    def test_supports_epub_uploads_with_canonical_content_type(self) -> None:
        """Accept EPUB extensions and assign the canonical upload media type."""
        self.assertIn(".epub", SUPPORTED_FILE_EXTENSIONS)
        self.assertEqual(DOCUMENT_CONTENT_TYPES[".epub"], "application/epub+zip")
        self.assertEqual(
            RagDocumentDialog._content_type_for_filename("A Book.EPUB"),
            "application/epub+zip",
        )


if __name__ == "__main__":
    unittest.main()
