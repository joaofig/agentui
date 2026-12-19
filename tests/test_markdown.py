import unittest

from src.services.markdown import extract_markdown_blocks, extract_markdown_chunks


class MarkdownTests(unittest.TestCase):
    def test_extracts_individual_blocks_without_splitting_fenced_code(self) -> None:
        """Return each Markdown block independently and preserve code spacing."""
        markdown = (
            "# Heading\n\n"
            "A **formatted** paragraph.\n\n"
            "```python\n"
            "first_line()\n\n"
            "second_line()\n"
            "```"
        )

        self.assertEqual(
            extract_markdown_blocks(markdown.encode()),
            [
                "# Heading",
                "A **formatted** paragraph.",
                "```python\nfirst_line()\n\nsecond_line()\n```",
            ],
        )

    def test_groups_blocks_at_word_target_without_splitting_blocks(self) -> None:
        """Start a new chunk at a blank boundary when the target would be passed."""
        first_block = " ".join(["first"] * 60)
        second_block = " ".join(["second"] * 60)

        chunks = extract_markdown_chunks(f"{first_block}\n\n{second_block}".encode())

        self.assertEqual(chunks, [first_block, second_block])

    def test_retains_markdown_formatting_and_fenced_code_blocks(self) -> None:
        """Keep headings, list lines, and blank lines inside fenced code intact."""
        markdown = (
            "# Heading\n\n"
            "A paragraph.\n\n"
            "```python\n"
            "first_line()\n\n"
            "second_line()\n"
            "```\n\n"
            "- first item\n"
            "- second item"
        )

        self.assertEqual(extract_markdown_chunks(markdown.encode()), [markdown])

    def test_keeps_an_indivisible_long_block_whole(self) -> None:
        """Do not split a single paragraph even when it exceeds the word target."""
        long_block = " ".join(["word"] * 120)

        self.assertEqual(extract_markdown_chunks(long_block.encode()), [long_block])

    def test_rejects_invalid_or_empty_markdown(self) -> None:
        """Reject malformed UTF-8, NUL characters, and whitespace-only input."""
        for content in (b"\xff", b"text\0", b" \n\t"):
            with (
                self.subTest(content=content),
                self.assertRaisesRegex(ValueError, "Markdown"),
            ):
                extract_markdown_chunks(content)
