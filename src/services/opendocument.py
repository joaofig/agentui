import io
import zipfile
from collections.abc import Iterator
from xml.etree import ElementTree

from beartype import beartype

from src.services.text import clean_block

_OFFICE_NS = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_TABLE_NS = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_DRAW_NS = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
_PRESENTATION_NS = "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"

_ODT_MIME_TYPE = "application/vnd.oasis.opendocument.text"
_ODP_MIME_TYPE = "application/vnd.oasis.opendocument.presentation"

_TEXT_PARAGRAPH = f"{{{_TEXT_NS}}}p"
_TEXT_HEADING = f"{{{_TEXT_NS}}}h"
_TEXT_SPACE = f"{{{_TEXT_NS}}}s"
_TEXT_TAB = f"{{{_TEXT_NS}}}tab"
_TEXT_LINE_BREAK = f"{{{_TEXT_NS}}}line-break"

_ODT_IGNORED_CONTAINERS = {
    f"{{{_TABLE_NS}}}table",
    f"{{{_DRAW_NS}}}frame",
    f"{{{_TEXT_NS}}}note",
    f"{{{_OFFICE_NS}}}annotation",
}
_ODP_IGNORED_CONTAINERS = {
    f"{{{_PRESENTATION_NS}}}notes",
    f"{{{_DRAW_NS}}}object",
    f"{{{_DRAW_NS}}}object-ole",
    f"{{{_DRAW_NS}}}applet",
    f"{{{_DRAW_NS}}}plugin",
}


def _read_content_xml(content: bytes, expected_mime_type: str) -> ElementTree.Element:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            mime_type = archive.read("mimetype").decode("ascii")
            if mime_type != expected_mime_type:
                raise ValueError(
                    f"Expected OpenDocument MIME type {expected_mime_type}, "
                    f"received {mime_type}."
                )
            xml_content = archive.read("content.xml")
    except (
        zipfile.BadZipFile,
        KeyError,
        UnicodeDecodeError,
        OSError,
        EOFError,
    ) as error:
        raise ValueError("Invalid or incomplete OpenDocument archive.") from error

    if b"<!DOCTYPE" in xml_content.upper():
        raise ValueError(
            "OpenDocument content must not contain a document type declaration."
        )

    try:
        return ElementTree.fromstring(xml_content)
    except ElementTree.ParseError as error:
        raise ValueError("OpenDocument content.xml is malformed.") from error


def _inline_text(
    element: ElementTree.Element, ignored_containers: frozenset[str] | set[str]
) -> str:
    if element.tag in ignored_containers:
        return ""
    if element.tag == _TEXT_SPACE:
        return " " * int(element.get(f"{{{_TEXT_NS}}}c", "1"))
    if element.tag == _TEXT_TAB:
        return "\t"
    if element.tag == _TEXT_LINE_BREAK:
        return "\n"

    parts = [element.text or ""]
    for child in element:
        parts.append(_inline_text(child, ignored_containers))
        parts.append(child.tail or "")
    return "".join(parts)


def _iter_paragraphs(
    element: ElementTree.Element,
    paragraph_tags: set[str],
    ignored_containers: set[str],
) -> Iterator[ElementTree.Element]:
    for child in element:
        if child.tag in ignored_containers:
            continue
        if child.tag in paragraph_tags:
            yield child
        else:
            yield from _iter_paragraphs(child, paragraph_tags, ignored_containers)


def _required_child(element: ElementTree.Element, path: str) -> ElementTree.Element:
    child = element.find(path)
    if child is None:
        raise ValueError(
            "OpenDocument content.xml is missing its expected document body."
        )
    return child


@beartype
def extract_odt_paragraphs(
    content: bytes, min_chars: int = 20
) -> list[dict[str, int | str]]:
    """Extract eligible body paragraphs from an OpenDocument Writer file.

    Args:
        content: The complete ODT file contents.
        min_chars: The minimum normalized paragraph length to include.

    Returns:
        Paragraph records in document order with an unknown page number of zero.
    """
    root = _read_content_xml(content, _ODT_MIME_TYPE)
    body = _required_child(root, f"./{{{_OFFICE_NS}}}body/{{{_OFFICE_NS}}}text")
    paragraph_tags = {_TEXT_PARAGRAPH, _TEXT_HEADING}
    paragraphs = []

    for paragraph in _iter_paragraphs(body, paragraph_tags, _ODT_IGNORED_CONTAINERS):
        text = clean_block(_inline_text(paragraph, _ODT_IGNORED_CONTAINERS))
        if len(text) >= min_chars:
            paragraphs.append({"page": 0, "text": text})

    return paragraphs


@beartype
def extract_odp_slides(content: bytes) -> tuple[int, list[dict[str, int | str]]]:
    """Extract normalized text from each nonempty slide in an OpenDocument Impress file.

    Args:
        content: The complete ODP file contents.

    Returns:
        The total slide count and text records for nonempty slides in presentation
        order. Each record contains the original one-based slide number and text.
    """
    root = _read_content_xml(content, _ODP_MIME_TYPE)
    presentation = _required_child(
        root, f"./{{{_OFFICE_NS}}}body/{{{_OFFICE_NS}}}presentation"
    )
    slides = presentation.findall(f"{{{_DRAW_NS}}}page")
    slide_records = []

    for slide_number, slide in enumerate(slides, start=1):
        slide_text = clean_block(
            " ".join(
                _inline_text(paragraph, _ODP_IGNORED_CONTAINERS)
                for paragraph in _iter_paragraphs(
                    slide, {_TEXT_PARAGRAPH}, _ODP_IGNORED_CONTAINERS
                )
            )
        )
        if slide_text:
            slide_records.append({"page": slide_number, "text": slide_text})

    return len(slides), slide_records
