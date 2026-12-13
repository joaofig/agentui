import io
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any, cast

import markdown2
from docx import Document
from docx.document import Document as WordDocument
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from docx.text.paragraph import Paragraph
from haystack.dataclasses import ChatMessage, ChatRole

if TYPE_CHECKING:
    from src.dtos.chat_thread import ChatThreadDTO


@dataclass(slots=True)
class _HtmlNode:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[str | _HtmlNode] = field(default_factory=list)


class _MarkdownHtmlParser(HTMLParser):
    _void_tags = {"br", "hr", "img", "input", "meta", "link"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _HtmlNode("root")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _HtmlNode(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)
        if tag not in self._void_tags:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack[-1].children.append(
            _HtmlNode(tag, {key: value or "" for key, value in attrs})
        )

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def create_chat_thread_docx(thread: ChatThreadDTO) -> bytes:
    """Create a Word document containing a chat thread's visible messages.

    Args:
        thread: The loaded chat thread and its serialized Haystack messages.

    Returns:
        The complete DOCX document as bytes.
    """
    document = Document()
    title = thread.title.strip() or f"Chat thread {thread.chat_id}"
    document.core_properties.title = title
    document.add_heading(title, level=0)

    for serialized_message in thread.content or []:
        message = ChatMessage.from_dict(serialized_message)
        if message.role not in {ChatRole.USER, ChatRole.ASSISTANT}:
            continue
        text = message.text or ""
        if not text.strip():
            continue

        speaker = "You" if message.role == ChatRole.USER else "Assistant"
        document.add_heading(speaker, level=2)
        _render_markdown(document, text)

    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _render_markdown(document: WordDocument, text: str) -> None:
    root = _parse_markdown(text)
    for child in root.children:
        if isinstance(child, _HtmlNode):
            _render_block(document, child)
        elif child.strip():
            _add_paragraph(document, child)


def _parse_markdown(text: str) -> _HtmlNode:
    html = markdown2.markdown(
        text,
        extras=["tables", "fenced-code-blocks", "task_list", "code-friendly"],
    )
    parser = _MarkdownHtmlParser()
    parser.feed(str(html))
    return parser.root


def _render_block(document: WordDocument, node: _HtmlNode) -> None:
    if node.tag == "p":
        _add_paragraph(document, node)
    elif node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        paragraph = document.add_heading(level=int(node.tag[1]))
        _render_inline(paragraph, node.children)
    elif node.tag in {"ul", "ol"}:
        _render_list(document, node)
    elif node.tag == "pre":
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Inches(0.25)
        paragraph.paragraph_format.space_after = Pt(6)
        run = paragraph.add_run(_text_content(node).rstrip("\n"))
        run.font.name = "Courier New"
        run.font.size = Pt(9)
    elif node.tag == "blockquote":
        for child in node.children:
            if isinstance(child, _HtmlNode) and child.tag == "p":
                paragraph = document.add_paragraph(style="Quote")
                _render_inline(paragraph, child.children)
            elif isinstance(child, _HtmlNode):
                _render_block(document, child)
    elif node.tag == "table":
        _render_table(document, node)
    elif node.tag == "hr":
        document.add_paragraph("―" * 20)
    else:
        for child in node.children:
            if isinstance(child, _HtmlNode):
                _render_block(document, child)
            elif child.strip():
                _add_paragraph(document, child)


def _add_paragraph(document: WordDocument, content: str | _HtmlNode) -> None:
    paragraph = document.add_paragraph()
    if isinstance(content, _HtmlNode):
        _render_inline(paragraph, content.children)
    else:
        paragraph.add_run(content)


def _render_list(document: WordDocument, node: _HtmlNode, depth: int = 0) -> None:
    style = "List Bullet" if node.tag == "ul" else "List Number"
    if depth:
        style = f"{style} {min(depth + 1, 3)}"

    for item in node.children:
        if not isinstance(item, _HtmlNode) or item.tag != "li":
            continue
        paragraph = document.add_paragraph(style=style)
        nested_lists: list[_HtmlNode] = []
        for child in item.children:
            if isinstance(child, _HtmlNode) and child.tag in {"ul", "ol"}:
                nested_lists.append(child)
            elif isinstance(child, _HtmlNode) and child.tag == "p":
                _render_inline(paragraph, child.children)
            elif isinstance(child, _HtmlNode):
                _render_inline(paragraph, [child])
            else:
                _render_inline(paragraph, [child])
        for nested_list in nested_lists:
            _render_list(document, nested_list, depth + 1)


def _render_table(document: WordDocument, node: _HtmlNode) -> None:
    rows = [row for row in _descendants(node, "tr")]
    column_count = max(
        (
            sum(
                isinstance(cell, _HtmlNode) and cell.tag in {"th", "td"}
                for cell in row.children
            )
            for row in rows
        ),
        default=0,
    )
    if not column_count:
        return

    table = document.add_table(rows=0, cols=column_count)
    table.style = "Table Grid"
    for row_node in rows:
        cells: list[_HtmlNode] = []
        for child in row_node.children:
            if isinstance(child, _HtmlNode) and child.tag in {"th", "td"}:
                cells.append(child)
        row = table.add_row()
        for index, cell in enumerate(cells):
            paragraph = row.cells[index].paragraphs[0]
            _render_inline(paragraph, cell.children, bold=cell.tag == "th")


def _descendants(node: _HtmlNode, tag: str) -> list[_HtmlNode]:
    matches = []
    for child in node.children:
        if isinstance(child, _HtmlNode):
            if child.tag == tag:
                matches.append(child)
            matches.extend(_descendants(child, tag))
    return matches


def _render_inline(
    paragraph: Paragraph,
    children: list[str | _HtmlNode],
    bold: bool = False,
    italic: bool = False,
    code: bool = False,
    strike: bool = False,
    link: str | None = None,
) -> None:
    for child in children:
        if isinstance(child, str):
            if child:
                _add_run(paragraph, child, bold, italic, code, strike, link)
            continue

        if child.tag == "br":
            paragraph.add_run().add_break()
        elif child.tag == "input":
            checked = "checked" in child.attrs
            _add_run(
                paragraph, "☑ " if checked else "☐ ", bold, italic, code, strike, link
            )
        elif child.tag == "img":
            _add_run(
                paragraph, child.attrs.get("alt", ""), bold, italic, code, strike, link
            )
        else:
            _render_inline(
                paragraph,
                child.children,
                bold=bold or child.tag in {"b", "strong"},
                italic=italic or child.tag in {"i", "em"},
                code=code or child.tag == "code",
                strike=strike or child.tag in {"del", "s", "strike"},
                link=child.attrs.get("href", link) if child.tag == "a" else link,
            )


def _add_run(
    paragraph: Paragraph,
    text: str,
    bold: bool,
    italic: bool,
    code: bool,
    strike: bool,
    link: str | None,
) -> None:
    run = paragraph.add_run(text)
    run.bold = bold or None
    run.italic = italic or None
    run.font.strike = strike or None
    if code:
        run.font.name = "Courier New"
    if link:
        run.underline = True
        relationship_id = paragraph.part.relate_to(
            link, RELATIONSHIP_TYPE.HYPERLINK, is_external=True
        )
        hyperlink = OxmlElement("w:hyperlink")
        hyperlink.set(qn("r:id"), relationship_id)
        run._r.getparent().remove(run._r)
        hyperlink.append(cast(Any, run._r))
        paragraph._p.append(hyperlink)


def _text_content(node: _HtmlNode) -> str:
    return "".join(
        child if isinstance(child, str) else _text_content(child)
        for child in node.children
    )
