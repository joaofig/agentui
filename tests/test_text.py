import unittest

from beartype.roar import BeartypeCallHintParamViolation

from src.services.text import clean_block, count_words


class CountWordsTests(unittest.TestCase):
    def test_counts_words_in_a_sentence(self) -> None:
        """Count words separated by spaces in a sentence."""
        self.assertEqual(count_words("The quick brown fox jumps over the lazy dog."), 9)

    def test_counts_words_separated_by_whitespace(self) -> None:
        """Count words separated by tabs and newlines."""
        self.assertEqual(count_words("one\ttwo\nthree"), 3)

    def test_ignores_punctuation_and_case(self) -> None:
        """Count case-insensitive words around punctuation."""
        self.assertEqual(count_words("Hello, WORLD! Don't stop."), 5)

    def test_returns_zero_for_empty_or_whitespace_text(self) -> None:
        """Return zero when the input contains no word characters."""
        for text in ("", " \t\n", "...!?", "---"):
            with self.subTest(text=text):
                self.assertEqual(count_words(text), 0)

    def test_counts_unicode_digits_and_underscores(self) -> None:
        """Count Unicode words, digits, and underscore-separated words."""
        self.assertEqual(count_words("café 東京 42 under_score"), 4)

    def test_rejects_non_string_input(self) -> None:
        """Reject values that do not match the string type hint."""
        with self.assertRaises(BeartypeCallHintParamViolation):
            count_words(None)


class CleanBlockTests(unittest.TestCase):
    def test_returns_empty_for_empty_text(self) -> None:
        """Return an empty string when the input is empty."""
        self.assertEqual(clean_block(""), "")

    def test_normalizes_whitespace(self) -> None:
        """Collapse spaces and line breaks into single spaces."""
        self.assertEqual(
            clean_block("  first   line\n  second   line  "), "first line second line"
        )

    def test_joins_hyphenated_line_breaks(self) -> None:
        """Join words split by a hyphen at a line break."""
        self.assertEqual(clean_block("inter-\nnational"), "international")

    def test_preserves_ordinary_hyphens(self) -> None:
        """Keep hyphens that do not mark a line-break split."""
        self.assertEqual(clean_block("state-of-the-art"), "state-of-the-art")

    def test_preserves_unicode(self) -> None:
        """Preserve Unicode text while normalizing its surrounding spaces."""
        self.assertEqual(clean_block("  café – 東京  "), "café – 東京")

    def test_removes_null_characters(self) -> None:
        """Remove null characters from the cleaned text."""
        self.assertEqual(clean_block("before\0after"), "beforeafter")

    def test_removes_null_characters_after_whitespace_normalization(self) -> None:
        """Preserve spaces created when nulls are removed after normalization."""
        self.assertEqual(clean_block("word \0 word"), "word  word")

    def test_rejects_non_string_input(self) -> None:
        """Reject values that do not match the string type hint."""
        with self.assertRaises(BeartypeCallHintParamViolation):
            clean_block(None)


if __name__ == "__main__":
    unittest.main()
