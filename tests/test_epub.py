import io
import unittest

from ebooklib import epub

from src.services.epub import extract_epub_sections


def _epub_bytes() -> bytes:
    book = epub.EpubBook()
    book.set_identifier("test-book")
    book.set_title("EPUB extraction test")
    book.set_language("en")

    first_section = epub.EpubHtml(
        uid="first",
        file_name="first.xhtml",
        content=(
            "<html><head><title>Head title should be excluded</title></head><body>"
            "<h1>  Café &amp; résumé </h1>"
            "<p>Inline <em>text</em> remains together.</p>"
            "<div>Block one</div><div>Block two</div>"
            "<script>Script content should be excluded.</script>"
            "<style>.hidden { color: red; }</style>"
            "</body></html>"
        ),
    )
    empty_section = epub.EpubHtml(
        uid="empty",
        file_name="empty.xhtml",
        content="<html><body><p> \n </p></body></html>",
    )
    third_section = epub.EpubHtml(
        uid="third",
        file_name="third.xhtml",
        content="<html><body><p>Third reading-order section.</p></body></html>",
    )
    non_spine_resource = epub.EpubHtml(
        uid="not-in-spine",
        file_name="not-in-spine.xhtml",
        content="<html><body>Non-spine content must not be indexed.</body></html>",
    )
    for item in (first_section, empty_section, third_section, non_spine_resource):
        book.add_item(item)

    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.toc = (
        epub.Link("first.xhtml", "First", "first"),
        epub.Link("third.xhtml", "Third", "third"),
    )
    book.spine = [("third", "yes"), ("empty", "yes"), ("first", "yes")]

    stream = io.BytesIO()
    epub.write_epub(stream, book)
    return stream.getvalue()


class ExtractEpubSectionsTests(unittest.TestCase):
    def test_extracts_normalized_text_in_spine_order(self) -> None:
        """Keep spine order and positions while excluding empty and
        non-spine content.
        """
        section_count, sections = extract_epub_sections(_epub_bytes())

        self.assertEqual(section_count, 3)
        self.assertEqual(
            sections,
            [
                {"page": 1, "text": "Third reading-order section."},
                {
                    "page": 3,
                    "text": (
                        "Café & résumé Inline text remains "
                        "together. Block one Block two"
                    ),
                },
            ],
        )

    def test_returns_empty_records_for_empty_spine_sections(self) -> None:
        """Count empty spine entries even when they produce no text records."""
        book = epub.EpubBook()
        book.set_identifier("empty-book")
        book.set_title("Empty EPUB")
        book.set_language("en")
        empty_section = epub.EpubHtml(
            uid="empty",
            file_name="empty.xhtml",
            content="<html><body><p> \n </p></body></html>",
        )
        book.add_item(empty_section)
        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())
        book.spine = [("empty", "yes")]

        stream = io.BytesIO()
        epub.write_epub(stream, book)

        self.assertEqual(extract_epub_sections(stream.getvalue()), (1, []))


if __name__ == "__main__":
    unittest.main()
