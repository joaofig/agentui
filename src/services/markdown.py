import re

from src.services.text import count_words

FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def extract_markdown_chunks(content: bytes, max_words: int = 100) -> list[str]:
    """Decode Markdown bytes and group complete blocks into searchable chunks.

    Args:
        content: UTF-8 encoded Markdown document content.
        max_words: Approximate maximum words per chunk.

    Returns:
        Markdown chunks with their block formatting retained.

    Raises:
        ValueError: If the content is invalid UTF-8, contains NUL, or is blank.
    """
    try:
        markdown = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Markdown document content is not valid UTF-8.") from exc

    if "\0" in markdown:
        raise ValueError("Markdown document contains a NUL character.")
    if not markdown.strip():
        raise ValueError("Markdown document contains no eligible text.")

    blocks: list[str] = []
    block_lines: list[str] = []
    fence: tuple[str, int] | None = None

    for line in markdown.splitlines():
        if fence is None and not line.strip():
            if block_lines:
                blocks.append("\n".join(block_lines))
                block_lines = []
            continue

        block_lines.append(line)
        fence_match = FENCE_PATTERN.match(line)
        if fence is None and fence_match:
            marker = fence_match.group(1)
            fence = (marker[0], len(marker))
        elif fence is not None:
            marker_char, marker_length = fence
            if re.fullmatch(
                rf" {{0,3}}{re.escape(marker_char)}{{{marker_length},}}\s*", line
            ):
                fence = None

    if block_lines:
        blocks.append("\n".join(block_lines))

    chunks: list[str] = []
    current_blocks: list[str] = []
    current_word_count = 0

    for block in blocks:
        block_word_count = count_words(block)
        if current_blocks and current_word_count + block_word_count > max_words:
            chunks.append("\n\n".join(current_blocks))
            current_blocks = []
            current_word_count = 0

        current_blocks.append(block)
        current_word_count += block_word_count

    if current_blocks:
        chunks.append("\n\n".join(current_blocks))

    return chunks
