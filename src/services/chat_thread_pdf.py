from __future__ import annotations

from html import escape
from urllib.parse import urlsplit

import pymupdf
from haystack.dataclasses import ChatMessage, ChatRole

from src.dtos.chat_thread import ChatThreadDTO
from src.services.chat_thread_docx import _HtmlNode, _parse_markdown

_SAFE_TAGS = {
    "a",
    "b",
    "blockquote",
    "br",
    "code",
    "del",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "strong",
    "strike",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "ul",
}
_VOID_TAGS = {"br", "hr"}
_DISCARDED_TAGS = {"embed", "iframe", "object", "script", "style", "svg"}


def create_chat_thread_pdf(thread: ChatThreadDTO) -> bytes:
    """Create a PDF containing a chat thread's visible messages.

    Args:
        thread: The loaded chat thread and its serialized Haystack messages.

    Returns:
        The complete PDF document as bytes.
    """
    title = thread.title.strip() or f"Chat thread {thread.chat_id}"
    content = [f"<h1>{escape(title)}</h1>"]

    for serialized_message in thread.content or []:
        message = ChatMessage.from_dict(serialized_message)
        if message.role not in {ChatRole.USER, ChatRole.ASSISTANT}:
            continue
        text = message.text or ""
        if not text.strip():
            continue

        speaker = "You" if message.role == ChatRole.USER else "Assistant"
        content.append(f"<h2>{speaker}</h2>")
        content.extend(
            _serialize_node(child) for child in _parse_markdown(text).children
        )

    html = f"""
        <!doctype html>
        <html>
          <head>
            <meta charset="utf-8">
            <style>
              body {{ font-family: sans-serif; font-size: 10pt; color: #222; }}
              h1 {{ font-size: 20pt; margin-bottom: 18pt; }}
              h2 {{ font-size: 15pt; margin-top: 20pt; }}
              pre, code {{ font-family: monospace; }}
              pre {{ background-color: #f0f0f0; padding: 6pt; }}
              blockquote {{ margin-left: 18pt; color: #555; }}
              table {{ border-collapse: collapse; width: 100%; }}
              th, td {{ border: 0.5pt solid #888; padding: 3pt; }}
              a {{ color: #1558a6; text-decoration: underline; }}
            </style>
          </head>
          <body>{"".join(content)}</body>
        </html>
    """
    story = pymupdf.Story(html)
    document = story.write_with_links(_page_rect)
    try:
        document.set_metadata({"title": title})
        return document.tobytes()
    finally:
        document.close()


def _page_rect(
    _rect_num: int, _filled: pymupdf.Rect
) -> tuple[pymupdf.Rect, pymupdf.Rect, None]:
    media_box = pymupdf.paper_rect("a4")
    return media_box, media_box + (42, 42, -42, -42), None


def _serialize_node(node: str | _HtmlNode) -> str:
    if isinstance(node, str):
        return escape(node, quote=False)
    if node.tag in _DISCARDED_TAGS:
        return ""
    if node.tag == "img":
        return escape(node.attrs.get("alt", ""), quote=False)
    if node.tag == "input":
        checkbox = "☑ " if "checked" in node.attrs else "☐ "
        return checkbox

    children = "".join(_serialize_node(child) for child in node.children)
    if node.tag not in _SAFE_TAGS:
        return children

    attributes = ""
    if node.tag == "a":
        href = _safe_link(node.attrs.get("href", ""))
        if href:
            attributes = f' href="{escape(href, quote=True)}"'
    if node.tag in _VOID_TAGS:
        return f"<{node.tag}{attributes}/>"
    return f"<{node.tag}{attributes}>{children}</{node.tag}>"


def _safe_link(href: str) -> str | None:
    if any(ord(character) < 32 for character in href):
        return None
    parsed = urlsplit(href.strip())
    if parsed.scheme.lower() in {"http", "https", "mailto"}:
        return href
    if not parsed.scheme and href.startswith("#"):
        return href
    return None
