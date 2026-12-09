import io
from html.parser import HTMLParser

from beartype import beartype
from ebooklib import epub

from src.services.text import clean_block


class _SectionTextParser(HTMLParser):
    """Collect visible section text while preserving block boundaries."""

    _BLOCK_TAGS = {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tr",
        "ul",
    }
    _IGNORED_TAGS = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record visible block starts and suppress script/style content.

        Args:
            tag: The normalized HTML tag name.
            attrs: The tag's parsed attributes.
        """
        if tag in self._IGNORED_TAGS:
            self._ignored_depth += 1
        elif not self._ignored_depth and tag in self._BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        """Record visible block ends and close ignored content regions.

        Args:
            tag: The normalized HTML tag name.
        """
        if tag in self._IGNORED_TAGS:
            self._ignored_depth = max(0, self._ignored_depth - 1)
        elif not self._ignored_depth and tag in self._BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        """Collect character data outside script and style elements.

        Args:
            data: The current HTML text node.
        """
        if not self._ignored_depth:
            self._parts.append(data)

    def _get_text(self) -> str:
        return "".join(self._parts)


@beartype
def extract_epub_sections(content: bytes) -> tuple[int, list[dict[str, int | str]]]:
    """Extract normalized text from nonempty EPUB spine sections.

    Args:
        content: The complete EPUB file contents.

    Returns:
        The total number of spine entries and text records for nonempty HTML
        sections in reading order. Each record contains the original one-based
        spine position and normalized text.
    """
    book = epub.read_epub(io.BytesIO(content))
    section_count = len(book.spine)
    sections = []

    for section_number, (item_id, _linear) in enumerate(book.spine, start=1):
        item = book.get_item_with_id(item_id)
        if item is None:
            raise ValueError(f"EPUB spine references missing item {item_id!r}.")
        if not isinstance(item, epub.EpubHtml):
            continue

        parser = _SectionTextParser()
        parser.feed(item.get_body_content().decode("utf-8-sig"))
        parser.close()
        text = clean_block(parser._get_text())
        if text:
            sections.append({"page": section_number, "text": text})

    return section_count, sections
