import base64
import copy
import csv
import hashlib
import http.client
import io
import ipaddress
import json
import math
import os
import re
import socket
import ssl
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult, quote, unquote, urljoin, urlsplit

import openpyxl
import pymupdf as fitz
import tiktoken
from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

SUPPORTED_FORMATS = {
    "csv",
    "docx",
    "html",
    "md",
    "markdown",
    "pdf",
    "pptx",
    "txt",
    "xlsx",
}
OCR_TEXT_THRESHOLD = 50
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_URL_REDIRECTS = 5
MAX_URL_DURATION_SECONDS = 20
URL_SOCKET_TIMEOUT_SECONDS = 5
MAX_CACHE_ENTRIES = 16
MAX_CACHE_BYTES = 16 * 1024 * 1024
CL100K_BPE_URL = (
    "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
)


@dataclass
class _Block:
    kind: str
    text: str = ""
    rows: list[list[str]] | None = None
    level: int = 2
    page: int | None = None
    section: str | None = None


_DOCUMENT_CACHE: OrderedDict[str, tuple[dict[str, Any], int]] = OrderedDict()
_DOCUMENT_CACHE_SIZE = 0
_DOCUMENT_CACHE_LOCK = threading.RLock()


def _format_name(filename: str) -> str:
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in SUPPORTED_FORMATS:
        supported = ", ".join(sorted(SUPPORTED_FORMATS))
        raise ValueError(
            f"Unsupported document format {suffix or '(no extension)'!r}. "
            f"Supported formats: {supported}."
        )
    return "markdown" if suffix in {"md", "markdown"} else suffix


def _parse_page_selection(pages: str, page_count: int) -> list[int]:
    selection = pages.strip().lower()
    if selection == "all":
        return list(range(1, page_count + 1))

    if page_count == 0:
        raise ValueError("Cannot select pages from a document with no pages.")

    last_match = re.fullmatch(r"last-(\d+)", selection)
    if last_match:
        count = int(last_match.group(1))
        if count == 0:
            raise ValueError("Page selection last-N requires N to be greater than 0.")
        return list(range(max(1, page_count - count + 1), page_count + 1))

    selected: list[int] = []
    for part in selection.split(","):
        part = part.strip()
        range_match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if range_match:
            first, last = map(int, range_match.groups())
            if first > last:
                raise ValueError(f"Invalid descending page range {part!r}.")
            selected.extend(range(first, last + 1))
        elif re.fullmatch(r"\d+", part):
            selected.append(int(part))
        else:
            raise ValueError(
                "Invalid page selection. Use 'all', page numbers, ranges, or 'last-N'."
            )

    if not selected or min(selected) < 1 or max(selected) > page_count:
        raise ValueError(f"Page selection must be between 1 and {page_count}.")
    return sorted(set(selected))


def _iso_date(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _xlsx_cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, ArrayFormula):
        return value.text or ""
    if isinstance(value, DataTableFormula):
        return ""
    return str(value)


def _base_metadata(
    filename: str,
    file_format: str,
    content_size: int,
    *,
    title: str | None = None,
    author: str | None = None,
    subject: str | None = None,
    creation_date: str | None = None,
    page_count: int | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    return {
        "title": title or Path(filename).stem,
        "author": author or None,
        "subject": subject or None,
        "creation_date": creation_date or None,
        "page_count": page_count,
        "language": language or None,
        "file_format": file_format,
        "file_size_bytes": content_size,
    }


def _markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""

    width = max(map(len, rows))
    normalized_rows = [row + [""] * (width - len(row)) for row in rows]
    escaped_rows = [
        [cell.replace("|", r"\|").replace("\n", "<br>") for cell in row]
        for row in normalized_rows
    ]
    header = "| " + " | ".join(escaped_rows[0]) + " |"
    separator = "| " + " | ".join(["---"] * width) + " |"
    body = ["| " + " | ".join(row) + " |" for row in escaped_rows[1:]]
    return "\n".join([header, separator, *body])


def _html_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    head = "".join(f"<th>{escape(cell)}</th>" for cell in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
        for row in rows[1:]
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _render_blocks(blocks: list[_Block], output_format: str) -> str:
    rendered: list[str] = []
    for block in blocks:
        if output_format == "html":
            if block.kind == "page":
                rendered.append(
                    f'<section data-page="{block.page}"><h2>Page {block.page}</h2>'
                    f"<p>{escape(block.text).replace(chr(10), '<br>')}</p></section>"
                )
            elif block.kind == "heading":
                level = min(max(block.level, 1), 6)
                rendered.append(f"<h{level}>{escape(block.text)}</h{level}>")
            elif block.kind == "table":
                rendered.append(_html_table(block.rows or []))
            else:
                rendered.append(f"<p>{escape(block.text).replace(chr(10), '<br>')}</p>")
        elif block.kind == "page":
            if output_format == "markdown":
                rendered.append(f"## Page {block.page}\n\n{block.text}")
            else:
                rendered.append(block.text)
        elif block.kind == "heading":
            if output_format == "markdown":
                rendered.append(f"{'#' * block.level} {block.text}")
            else:
                rendered.append(block.text)
        elif block.kind == "table":
            rows = block.rows or []
            rendered.append(
                _markdown_table(rows)
                if output_format == "markdown"
                else "\n".join("\t".join(row) for row in rows)
            )
        else:
            rendered.append(block.text)
    return "\n\n".join(rendered)


def _safe_link(url: str) -> bool:
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return False
    return not parsed.scheme or parsed.scheme.lower() in {"http", "https", "mailto"}


def _table_result(rows: list[list[Any]], page: int) -> dict[str, Any] | None:
    normalized_rows = [
        ["" if value is None else str(value) for value in row] for row in rows
    ]
    normalized_rows = [row for row in normalized_rows if any(cell for cell in row)]
    if not normalized_rows:
        return None
    width = max(map(len, normalized_rows))
    normalized_rows = [row + [""] * (width - len(row)) for row in normalized_rows]
    nonempty_columns = [
        column for column in range(width) if any(row[column] for row in normalized_rows)
    ]
    normalized_rows = [
        [row[column] for column in nonempty_columns] for row in normalized_rows
    ]
    return {
        "page": page,
        "headers": normalized_rows[0],
        "rows": normalized_rows[1:],
        "caption": None,
    }


def _tables_from_blocks(blocks: list[_Block]) -> list[dict[str, Any]]:
    tables = []
    for block in blocks:
        if block.kind == "table":
            result = _table_result(block.rows or [], block.page or 0)
            if result is not None:
                tables.append(result)
    return tables


def _ocr_page(page: fitz.Page, language: str) -> str:
    text_page = page.get_textpage_ocr(language=language, dpi=150, full=True)
    return page.get_text("text", textpage=text_page, sort=True).strip()


def _extract_pdf_page_text(page: fitz.Page) -> str:
    return page.get_text("text", sort=True).strip()


def _extract_pdf_page_links(page: fitz.Page) -> list[dict[str, Any]]:
    return page.get_links()


def _parse_pdf(
    content: bytes,
    pages: str,
    filename: str,
    *,
    ocr: str,
    ocr_language: str,
    extract_tables: bool,
    extract_links: bool,
) -> tuple[
    list[_Block],
    dict[str, Any],
    int,
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[int],
    list[str],
]:
    blocks: list[_Block] = []
    tables: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    ocr_pages: list[int] = []
    warnings: list[str] = []
    with fitz.open(stream=content, filetype="pdf") as document:
        page_count = len(document)
        selected_pages = _parse_page_selection(pages, page_count)
        for page_number in selected_pages:
            try:
                page = document[page_number - 1]
                native_text = _extract_pdf_page_text(page)
            except Exception as exc:
                warnings.append(
                    f"Page extraction failed on page {page_number}: "
                    f"{type(exc).__name__}: {exc}"
                )
                blocks.append(_Block(kind="page", page=page_number))
                continue
            page_text = native_text
            if ocr == "always" or (
                ocr == "auto" and len(native_text.strip()) < OCR_TEXT_THRESHOLD
            ):
                try:
                    ocr_text = _ocr_page(page, ocr_language)
                    if ocr_text:
                        page_text = ocr_text
                        ocr_pages.append(page_number)
                except Exception as exc:
                    warnings.append(
                        f"OCR failed on page {page_number}: {type(exc).__name__}: {exc}"
                    )
            blocks.append(_Block(kind="page", text=page_text, page=page_number))

            if extract_tables:
                try:
                    for table in page.find_tables().tables:
                        result = _table_result(table.extract(), page_number)
                        if result is not None:
                            tables.append(result)
                except Exception as exc:
                    warnings.append(
                        f"Table extraction failed on page {page_number}: "
                        f"{type(exc).__name__}: {exc}"
                    )

            if extract_links:
                try:
                    page_links = _extract_pdf_page_links(page)
                except Exception as exc:
                    warnings.append(
                        f"Link extraction failed on page {page_number}: "
                        f"{type(exc).__name__}: {exc}"
                    )
                    page_links = []
                for link in page_links:
                    try:
                        url = link.get("uri")
                        if url and _safe_link(url):
                            rect = fitz.Rect(link.get("from", (0, 0, 0, 0)))
                            links.append(
                                {
                                    "url": url,
                                    "text": page.get_textbox(rect).strip(),
                                    "page": page_number,
                                }
                            )
                    except Exception as exc:
                        warnings.append(
                            f"Link extraction failed on page {page_number}: "
                            f"{type(exc).__name__}: {exc}"
                        )

        pdf_metadata = document.metadata or {}
        metadata = _base_metadata(
            filename,
            "pdf",
            len(content),
            title=pdf_metadata.get("title"),
            author=pdf_metadata.get("author"),
            subject=pdf_metadata.get("subject"),
            creation_date=pdf_metadata.get("creationDate"),
            page_count=page_count,
        )
    return blocks, metadata, len(selected_pages), tables, links, ocr_pages, warnings


def _parse_docx(content: bytes, filename: str) -> tuple[list[_Block], dict[str, Any]]:
    document = DocxDocument(io.BytesIO(content))
    blocks: list[_Block] = []
    for element in document.element.body.iterchildren():
        if isinstance(element, CT_P):
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()
            if not text:
                continue
            paragraph_style = paragraph.style
            style_name = paragraph_style.name if paragraph_style is not None else ""
            heading_match = re.fullmatch(r"Heading (\d+)", style_name)
            if heading_match:
                blocks.append(
                    _Block(
                        kind="heading",
                        text=text,
                        level=min(int(heading_match.group(1)), 6),
                    )
                )
            else:
                blocks.append(_Block(kind="paragraph", text=text))
        elif isinstance(element, CT_Tbl):
            table = Table(element, document)
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if rows:
                blocks.append(_Block(kind="table", rows=rows))

    properties = document.core_properties
    metadata = _base_metadata(
        filename,
        "docx",
        len(content),
        title=properties.title,
        author=properties.author,
        subject=properties.subject,
        creation_date=_iso_date(properties.created),
    )
    return blocks, metadata


def _parse_xlsx(content: bytes, filename: str) -> tuple[list[_Block], dict[str, Any]]:
    workbook = openpyxl.load_workbook(
        io.BytesIO(content), read_only=True, data_only=True
    )
    blocks: list[_Block] = []
    try:
        for worksheet in workbook.worksheets:
            blocks.append(_Block(kind="heading", text=worksheet.title, level=2))
            rows = [
                [_xlsx_cell_text(value) for value in row]
                for row in worksheet.iter_rows(values_only=True)
            ]
            while rows and not any(cell for cell in rows[-1]):
                rows.pop()
            if rows:
                blocks.append(_Block(kind="table", rows=rows))

        properties = workbook.properties
        metadata = _base_metadata(
            filename,
            "xlsx",
            len(content),
            title=properties.title,
            author=properties.creator,
            subject=properties.subject,
            creation_date=_iso_date(properties.created),
        )
    finally:
        workbook.close()
    return blocks, metadata


class _HTMLDocumentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[_Block] = []
        self.links: list[dict[str, Any]] = []
        self.title = ""
        self.language: str | None = None
        self._title_parts: list[str] = []
        self._parts: list[str] = []
        self._kind = "paragraph"
        self._level = 2
        self._table_depth = 0
        self._table_rows: list[list[str]] = []
        self._table_row: list[str] = []
        self._cell_parts: list[str] | None = None
        self._anchor_stack: list[dict[str, Any]] = []
        self._skip_depth = 0
        self._in_title = False

    def _flush(self) -> None:
        text = re.sub(r"\s+", " ", " ".join(self._parts)).strip()
        if text:
            self.blocks.append(
                _Block(kind=self._kind, text=text, level=self._level, page=0)
            )
        self._parts.clear()
        self._kind = "paragraph"
        self._level = 2

    def _record_link(self, url: str) -> None:
        text = re.sub(r"\s+", " ", " ".join(self._anchor_stack[-1]["text"])).strip()
        if url and text and _safe_link(url):
            self.links.append({"url": url, "text": text, "page": 0})

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "html":
            self.language = attributes.get("lang")
        if tag == "title":
            self._in_title = True
            return
        if tag == "a":
            self._anchor_stack.append({"url": attributes.get("href") or "", "text": []})
        if tag == "table":
            if self._table_depth == 0:
                self._flush()
                self._table_rows = []
            self._table_depth += 1
            return
        if self._table_depth:
            if tag == "tr":
                self._table_row = []
            elif tag in {"td", "th"}:
                self._cell_parts = []
            return
        if re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self._kind = "heading"
            self._level = int(tag[1])
        elif tag in {"p", "li", "pre", "blockquote", "div"}:
            self._flush()
        elif tag == "br":
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip_depth:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self.title = re.sub(r"\s+", " ", " ".join(self._title_parts)).strip()
            self._in_title = False
            return
        if tag == "a" and self._anchor_stack:
            anchor = self._anchor_stack.pop()
            self._anchor_stack.append(anchor)
            self._record_link(anchor["url"])
            self._anchor_stack.pop()
        if tag == "table" and self._table_depth:
            self._table_depth -= 1
            if self._table_depth == 0 and self._table_rows:
                self.blocks.append(_Block(kind="table", rows=self._table_rows, page=0))
                self._table_rows = []
            return
        if self._table_depth:
            if tag in {"td", "th"} and self._cell_parts is not None:
                self._table_row.append(
                    re.sub(r"\s+", " ", " ".join(self._cell_parts)).strip()
                )
                self._cell_parts = None
            elif tag == "tr" and self._table_row:
                self._table_rows.append(self._table_row)
                self._table_row = []
            return
        if re.fullmatch(r"h[1-6]", tag) or tag in {
            "p",
            "li",
            "pre",
            "blockquote",
            "div",
        }:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self._title_parts.append(data)
            return
        if self._anchor_stack:
            self._anchor_stack[-1]["text"].append(data)
        if self._table_depth:
            if self._cell_parts is not None:
                self._cell_parts.append(data)
            return
        self._parts.append(data)

    def close(self) -> None:
        super().close()
        self._flush()


def _parse_html(
    content: bytes, filename: str
) -> tuple[list[_Block], dict[str, Any], list[dict[str, Any]]]:
    text = _decode_text(content, "HTML")
    parser = _HTMLDocumentParser()
    parser.feed(text)
    parser.close()
    metadata = _base_metadata(
        filename,
        "html",
        len(content),
        title=parser.title,
        language=parser.language,
    )
    return parser.blocks, metadata, parser.links


def _decode_text(content: bytes, file_format: str) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{file_format.upper()} document content is not valid UTF-8."
        ) from exc


def _parse_pptx(
    content: bytes, filename: str, pages: str, extract_links: bool
) -> tuple[list[_Block], dict[str, Any], int, list[dict[str, Any]]]:
    presentation = Presentation(io.BytesIO(content))
    page_count = len(presentation.slides)
    selected_pages = _parse_page_selection(pages, page_count)
    blocks: list[_Block] = []
    links: list[dict[str, Any]] = []
    for slide_number in selected_pages:
        slide = presentation.slides[slide_number - 1]
        blocks.append(
            _Block(
                kind="heading", text=f"Slide {slide_number}", level=2, page=slide_number
            )
        )
        for shape in slide.shapes:
            if shape.has_table:
                rows = [
                    [cell.text.strip() for cell in row.cells]
                    for row in shape.table.rows
                ]
                blocks.append(_Block(kind="table", rows=rows, page=slide_number))
                continue
            if not shape.has_text_frame:
                continue
            text = shape.text.strip()
            if text:
                blocks.append(_Block(kind="paragraph", text=text, page=slide_number))
            if extract_links:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        url = run.hyperlink.address
                        if url and _safe_link(url):
                            links.append(
                                {
                                    "url": url,
                                    "text": run.text,
                                    "page": slide_number,
                                }
                            )

    properties = presentation.core_properties
    metadata = _base_metadata(
        filename,
        "pptx",
        len(content),
        title=properties.title,
        author=properties.author,
        subject=properties.subject,
        creation_date=_iso_date(properties.created),
        page_count=page_count,
    )
    return blocks, metadata, len(selected_pages), links


def _parse_simple_format(
    content: bytes, filename: str, file_format: str
) -> tuple[list[_Block], dict[str, Any]]:
    text = _decode_text(content, file_format)
    if file_format == "csv":
        try:
            rows = [[cell for cell in row] for row in csv.reader(io.StringIO(text))]
        except csv.Error as exc:
            raise ValueError("CSV document could not be parsed.") from exc
        blocks = [_Block(kind="table", rows=rows)] if rows else []
    else:
        blocks = [_Block(kind="paragraph", text=text)] if text else []
    return blocks, _base_metadata(filename, file_format, len(content))


def _encoded_image(image_bytes: bytes, image_format: str, page: int) -> dict[str, Any]:
    return {
        "page": page,
        "format": image_format.lower(),
        "data_base64": base64.b64encode(image_bytes).decode("ascii"),
    }


def _grouped_picture_shapes(shapes: Any) -> list[Any]:
    pictures = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            pictures.append(shape)
        elif shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            pictures.extend(_grouped_picture_shapes(shape.shapes))
    return pictures


def _extract_document_images(
    content: bytes, file_format: str, pages: str
) -> tuple[list[dict[str, Any]], list[str]]:
    images: list[dict[str, Any]] = []
    warnings: list[str] = []
    if file_format == "pdf":
        try:
            with fitz.open(stream=content, filetype="pdf") as document:
                selected_pages = _parse_page_selection(pages, len(document))
                for page_number in selected_pages:
                    page = document[page_number - 1]
                    seen_xrefs: set[int] = set()
                    for image_info in page.get_images(full=True):
                        xref = image_info[0]
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        try:
                            extracted = document.extract_image(xref)
                            image_bytes = extracted.get("image", b"")
                            if image_bytes:
                                images.append(
                                    _encoded_image(
                                        image_bytes,
                                        extracted.get("ext", "bin"),
                                        page_number,
                                    )
                                )
                        except Exception as exc:
                            warnings.append(
                                f"Image extraction failed on PDF page {page_number}: "
                                f"{type(exc).__name__}: {exc}"
                            )
        except Exception as exc:
            warnings.append(f"PDF image extraction failed: {type(exc).__name__}: {exc}")
    elif file_format == "docx":
        try:
            document = DocxDocument(io.BytesIO(content))
            image_parts = (
                part
                for part in document.part.related_parts.values()
                if part.content_type.startswith("image/")
            )
            for image_number, image_part in enumerate(image_parts, start=1):
                try:
                    image_format = image_part.content_type.partition("/")[2]
                    images.append(_encoded_image(image_part.blob, image_format, 0))
                except Exception as exc:
                    warnings.append(
                        f"Image extraction failed for DOCX image {image_number}: "
                        f"{type(exc).__name__}: {exc}"
                    )
        except Exception as exc:
            warnings.append(
                f"DOCX image extraction failed: {type(exc).__name__}: {exc}"
            )
    elif file_format == "pptx":
        try:
            presentation = Presentation(io.BytesIO(content))
            selected_pages = _parse_page_selection(pages, len(presentation.slides))
            for page_number in selected_pages:
                slide = presentation.slides[page_number - 1]
                for image_number, shape in enumerate(
                    _grouped_picture_shapes(slide.shapes), start=1
                ):
                    try:
                        image = shape.image
                        images.append(
                            _encoded_image(image.blob, image.ext, page_number)
                        )
                    except Exception as exc:
                        warnings.append(
                            f"Image extraction failed on PPTX slide {page_number}, "
                            f"image {image_number}: {type(exc).__name__}: {exc}"
                        )
        except Exception as exc:
            warnings.append(
                f"PPTX image extraction failed: {type(exc).__name__}: {exc}"
            )
    return images, warnings


def _extract_pptx_notes(
    content: bytes, pages: str
) -> tuple[list[dict[str, Any]], list[str]]:
    notes: list[dict[str, Any]] = []
    warnings: list[str] = []
    try:
        presentation = Presentation(io.BytesIO(content))
        selected_pages = _parse_page_selection(pages, len(presentation.slides))
        for page_number in selected_pages:
            try:
                frame = presentation.slides[
                    page_number - 1
                ].notes_slide.notes_text_frame
                text = frame.text.strip() if frame is not None else ""
                if text:
                    notes.append({"page": page_number, "text": text})
            except Exception as exc:
                warnings.append(
                    f"Speaker notes extraction failed on PPTX slide {page_number}: "
                    f"{type(exc).__name__}: {exc}"
                )
    except Exception as exc:
        warnings.append(
            f"PPTX speaker notes extraction failed: {type(exc).__name__}: {exc}"
        )
    return notes, warnings


_LATEX_FORMULA_PATTERN = re.compile(
    r"\$\$(?P<display_dollar>.+?)\$\$"
    r"|\\\[(?P<display_bracket>.+?)\\\]"
    r"|\\\((?P<inline_paren>.+?)\\\)"
    r"|(?<!\$)\$(?!\$)(?P<inline_dollar>.+?)(?<!\$)\$(?!\$)",
    re.DOTALL,
)


def _extract_document_formulas(
    content: bytes, file_format: str, filename: str, blocks: list[_Block]
) -> tuple[list[dict[str, Any]], list[str]]:
    formulas: list[dict[str, Any]] = []
    warnings: list[str] = []
    for block in blocks:
        source_texts = [block.text] if block.text else []
        if block.rows:
            source_texts.extend(cell for row in block.rows for cell in row)
        for text in source_texts:
            for match in _LATEX_FORMULA_PATTERN.finditer(text):
                formula = next(value for value in match.groupdict().values() if value)
                formula = formula.strip()
                if formula:
                    formulas.append(
                        {
                            "formula": formula,
                            "kind": "latex",
                            "source": filename,
                            "page": block.page or 0,
                        }
                    )

    if file_format == "xlsx":
        workbook = None
        try:
            workbook = openpyxl.load_workbook(io.BytesIO(content), data_only=False)
            for worksheet in workbook.worksheets:
                for row in worksheet.iter_rows():
                    for cell in row:
                        value = cell.value
                        if isinstance(value, ArrayFormula):
                            expression = value.text or ""
                        elif isinstance(value, DataTableFormula):
                            expression = getattr(value, "text", "") or ""
                        elif cell.data_type == "f" and isinstance(value, str):
                            expression = value
                        else:
                            continue
                        if not expression:
                            warnings.append(
                                f"Formula in {worksheet.title}!{cell.coordinate} "
                                "could not be represented as text."
                            )
                            continue
                        if not expression.startswith("="):
                            expression = f"={expression}"
                        formulas.append(
                            {
                                "formula": expression,
                                "kind": "spreadsheet",
                                "source": filename,
                                "page": 0,
                                "location": f"{worksheet.title}!{cell.coordinate}",
                            }
                        )
        except Exception as exc:
            warnings.append(
                f"Spreadsheet formula extraction failed: {type(exc).__name__}: {exc}"
            )
        finally:
            if workbook is not None:
                workbook.close()
    return formulas, warnings


_SCALAR_SCHEMA_TYPES = {"string", "number", "integer", "boolean", "date"}


def _schema_type(specification: Any, field: str) -> str:
    if isinstance(specification, str):
        field_type = specification
    elif isinstance(specification, dict):
        field_type = specification.get("type")
    else:
        field_type = None
    if not isinstance(field_type, str):
        raise ValueError(f"Schema field {field!r} must specify a supported type.")
    field_type = field_type.lower()
    if field_type not in _SCALAR_SCHEMA_TYPES:
        raise ValueError(f"Unsupported schema type {field_type!r} for field {field!r}.")
    return field_type


def _validated_schema(schema: Any) -> dict[str, tuple[str, dict[str, str] | None]]:
    if not isinstance(schema, dict) or not schema:
        raise ValueError("schema must be a non-empty object of field specifications.")
    validated: dict[str, tuple[str, dict[str, str] | None]] = {}
    for field, specification in schema.items():
        if not isinstance(field, str) or not field.strip():
            raise ValueError("Schema field names must be non-empty strings.")
        if isinstance(specification, dict) and specification.get("type") == "array":
            items = specification.get("items")
            if not isinstance(items, dict) or not items:
                raise ValueError(
                    f"Array schema field {field!r} requires an item field mapping."
                )
            item_types: dict[str, str] = {}
            for item_field, item_specification in items.items():
                if not isinstance(item_field, str) or not item_field.strip():
                    raise ValueError(
                        f"Array schema field {field!r} has an invalid item name."
                    )
                item_types[item_field] = _schema_type(item_specification, item_field)
            validated[field] = ("array", item_types)
        else:
            validated[field] = (_schema_type(specification, field), None)
    return validated


def _normalized_label(value: str) -> str:
    return re.sub(r"[\s_-]+", " ", value.strip()).casefold()


def _convert_schema_value(value: str, field_type: str) -> tuple[Any, bool]:
    value = value.strip()
    if not value:
        return None, False
    try:
        if field_type == "string":
            return value, True
        if field_type == "number":
            number = float(value)
            if not math.isfinite(number):
                return None, False
            return (int(number) if number.is_integer() else number), True
        if field_type == "integer":
            return int(value), True
        if field_type == "boolean":
            normalized = value.casefold()
            if normalized in {"true", "yes", "y", "1"}:
                return True, True
            if normalized in {"false", "no", "n", "0"}:
                return False, True
            return None, False
        if field_type == "date":
            return date.fromisoformat(value).isoformat(), True
    except ValueError, OverflowError:
        return None, False
    return None, False


def _field_result(value: Any, status: str, evidence: list[str]) -> dict[str, Any]:
    return {
        "value": value,
        "status": status,
        "evidence": evidence,
        "confidence": None,
    }


def _extract_schema_fields(
    schema: dict[str, tuple[str, dict[str, str] | None]],
    blocks: list[_Block],
    tables: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    extracted: dict[str, dict[str, Any]] = {}
    for field, (field_type, item_types) in schema.items():
        if field_type == "array" and item_types is not None:
            expected_headers = {
                item_field: _normalized_label(item_field) for item_field in item_types
            }
            matching_tables = []
            for table in tables:
                header_indexes: dict[str, int] = {}
                for index, header in enumerate(table["headers"]):
                    header_indexes.setdefault(_normalized_label(header), index)
                if all(
                    header in header_indexes for header in expected_headers.values()
                ):
                    matching_tables.append((table, header_indexes))
            if not matching_tables:
                extracted[field] = _field_result(None, "missing", [])
                continue
            if len(matching_tables) > 1:
                evidence = [
                    f"Table on page {table['page']} matches the requested array."
                    for table, _ in matching_tables
                ]
                extracted[field] = _field_result(None, "ambiguous", evidence)
                continue
            table, header_indexes = matching_tables[0]
            values = []
            evidence = [f"Table on page {table['page']} with matching headers."]
            invalid = False
            for row_number, row in enumerate(table["rows"], start=1):
                converted_row: dict[str, Any] = {}
                row_evidence = []
                for item_field, item_type in item_types.items():
                    raw_value = (
                        row[header_indexes[_normalized_label(item_field)]]
                        if header_indexes[_normalized_label(item_field)] < len(row)
                        else ""
                    )
                    converted, valid = _convert_schema_value(raw_value, item_type)
                    row_evidence.append(f"{item_field}={raw_value}")
                    if not valid:
                        invalid = True
                    converted_row[item_field] = converted
                values.append(converted_row)
                evidence.append(f"Row {row_number}: " + ", ".join(row_evidence))
            extracted[field] = _field_result(
                None if invalid else values, "invalid" if invalid else "found", evidence
            )
            continue

        label = _normalized_label(field)
        label_pattern = re.compile(
            rf"^\s*{re.escape(label)}\s*[:=]\s*(.*?)\s*$", re.IGNORECASE
        )
        candidates: list[tuple[str, str]] = []
        for block in blocks:
            if block.kind == "table":
                continue
            for line in block.text.splitlines():
                match = label_pattern.fullmatch(line)
                if match:
                    candidates.append((match.group(1), line.strip()))
        if not candidates:
            extracted[field] = _field_result(None, "missing", [])
            continue
        converted_values = [
            _convert_schema_value(raw_value, field_type) for raw_value, _ in candidates
        ]
        evidence = [item_evidence for _, item_evidence in candidates]
        distinct_values = {
            json.dumps(value, ensure_ascii=False, sort_keys=True)
            if valid
            else f"invalid:{raw_value.strip().casefold()}"
            for (raw_value, _), (value, valid) in zip(
                candidates, converted_values, strict=True
            )
        }
        if len(distinct_values) > 1:
            extracted[field] = _field_result(None, "ambiguous", evidence)
        elif not converted_values[0][1]:
            extracted[field] = _field_result(None, "invalid", evidence)
        else:
            extracted[field] = _field_result(converted_values[0][0], "found", evidence)
    return extracted


def _encoding_cache_path() -> Path:
    cache_dir = (
        os.environ.get("TIKTOKEN_CACHE_DIR")
        or os.environ.get("DATA_GYM_CACHE_DIR")
        or str(Path(tempfile.gettempdir()) / "data-gym-cache")
    )
    cache_key = hashlib.sha1(CL100K_BPE_URL.encode()).hexdigest()
    return Path(cache_dir) / cache_key


def _get_tokenizer() -> Any:
    if not _encoding_cache_path().is_file():
        raise RuntimeError(
            "The cl100k_base tokenizer data is not cached locally; install or warm "
            "the tiktoken cache before requesting chunks."
        )
    return tiktoken.get_encoding("cl100k_base")


def _encode(encoding: Any, text: str) -> list[int]:
    return encoding.encode(text, disallowed_special=())


def _split_long_text(
    text: str, encoding: Any, chunk_size: int, chunk_overlap: int
) -> list[str]:
    if len(_encode(encoding, text)) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        low = start + 1
        high = len(text)
        end = start
        while low <= high:
            midpoint = (low + high) // 2
            if len(_encode(encoding, text[start:midpoint])) <= chunk_size:
                end = midpoint
                low = midpoint + 1
            else:
                high = midpoint - 1
        if end == start:
            end = start + 1
        chunks.append(text[start:end])
        if end == len(text):
            break

        next_start = end
        if chunk_overlap:
            candidate_start = end - 1
            while candidate_start > start:
                if len(_encode(encoding, text[candidate_start:end])) > chunk_overlap:
                    break
                next_start = candidate_start
                candidate_start -= 1
        start = next_start
    return chunks


def _tail_by_tokens(text: str, encoding: Any, token_limit: int) -> str:
    start = len(text)
    while start > 0 and len(_encode(encoding, text[start - 1 :])) <= token_limit:
        start -= 1
    return text[start:]


def _split_page_text(
    text: str, encoding: Any, chunk_size: int, chunk_overlap: int
) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n{2,}", text) if part.strip()]
    pieces = []
    for paragraph in paragraphs:
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", paragraph)
            if sentence.strip()
        ]
        for sentence in sentences:
            pieces.extend(
                _split_long_text(sentence, encoding, chunk_size, chunk_overlap)
            )
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(_encode(encoding, candidate)) <= chunk_size:
            current = candidate
            continue
        if current:
            chunks.append(current)
            prefix = _tail_by_tokens(current, encoding, chunk_overlap)
            while (
                prefix and len(_encode(encoding, f"{prefix}\n\n{piece}")) > chunk_size
            ):
                prefix = prefix[1:]
            current = f"{prefix}\n\n{piece}" if prefix else piece
        else:
            current = piece
    if current:
        chunks.append(current)
    return chunks


def _chunk_blocks(
    blocks: list[_Block],
    encoding: Any,
    chunk_size: int,
    chunk_overlap: int,
    source: str,
) -> tuple[list[dict[str, Any]], int]:
    page_texts: list[tuple[int, str | None, list[str]]] = []
    current_section: str | None = None
    for block in blocks:
        if block.kind == "heading":
            current_section = block.text.strip() or current_section
        page = block.page or 0
        section = block.section or current_section
        if page_texts and page_texts[-1][:2] == (page, section):
            page_texts[-1][2].append(_block_chunk_text(block))
        else:
            page_texts.append((page, section, [_block_chunk_text(block)]))

    chunks: list[dict[str, Any]] = []
    total_tokens = 0
    for page, section, parts in page_texts:
        text = "\n\n".join(part for part in parts if part).strip()
        if not text:
            continue
        total_tokens += len(_encode(encoding, text))
        for chunk_text in _split_page_text(text, encoding, chunk_size, chunk_overlap):
            chunks.append(
                {
                    "chunk_id": len(chunks),
                    "text": chunk_text,
                    "page_start": page,
                    "page_end": page,
                    "source": source,
                    "section": section,
                    "token_count": len(_encode(encoding, chunk_text)),
                }
            )
    return chunks, total_tokens


def _block_chunk_text(block: _Block) -> str:
    if block.kind == "page":
        return block.text
    return _render_blocks([block], "markdown")


def _validated_url(url: str) -> tuple[SplitResult, str, int]:
    if not isinstance(url, str) or not url or url != url.strip():
        raise ValueError(
            "url must be a non-empty HTTP(S) URL without surrounding spaces."
        )
    if any(ord(character) < 32 or ord(character) == 127 for character in url):
        raise ValueError("url must not contain control characters.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("url contains an invalid host or port.") from exc
    if parts.scheme.lower() not in {"http", "https"}:
        raise ValueError("url scheme must be HTTP or HTTPS.")
    hostname = parts.hostname
    if not hostname or parts.username is not None or parts.password is not None:
        raise ValueError("url must have a hostname and must not contain credentials.")
    try:
        host = hostname.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("url hostname is invalid.") from exc
    default_port = 443 if parts.scheme.lower() == "https" else 80
    return parts, host, port if port is not None else default_port


def _resolve_public_addresses(host: str, port: int) -> list[tuple[Any, ...]]:
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Unable to resolve URL host {host!r}.") from exc
    if not addresses:
        raise ValueError(f"URL host {host!r} has no addresses.")

    for address in addresses:
        try:
            ip = ipaddress.ip_address(address[4][0].split("%", maxsplit=1)[0])
        except (IndexError, ValueError) as exc:
            raise ValueError(
                f"URL host {host!r} resolved to an invalid address."
            ) from exc
        if not ip.is_global:
            raise ValueError(
                f"URL host {host!r} resolves to a non-public network address."
            )
    return addresses


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(
        self, host: str, port: int, timeout: float, addresses: list[tuple[Any, ...]]
    ) -> None:
        super().__init__(host, port, timeout=timeout)
        self._resolved_addresses = addresses

    def _connect_to_resolved_address(self) -> socket.socket:
        last_error: OSError | None = None
        for family, socktype, protocol, _, address in self._resolved_addresses:
            sock = socket.socket(family, socktype, protocol)
            sock.settimeout(self.timeout)
            try:
                sock.connect(address)
                return sock
            except OSError as exc:
                last_error = exc
                sock.close()
        if last_error is not None:
            raise last_error
        raise OSError("No usable public address was resolved for the URL host.")

    def connect(self) -> None:
        self.sock = self._connect_to_resolved_address()


class _PinnedHTTPSConnection(_PinnedHTTPConnection):
    def __init__(
        self,
        host: str,
        port: int,
        timeout: float,
        addresses: list[tuple[Any, ...]],
    ) -> None:
        super().__init__(host, port, timeout, addresses)
        self._context = ssl.create_default_context()

    def connect(self) -> None:
        sock = self._connect_to_resolved_address()
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except Exception:
            sock.close()
            raise


def _open_pinned_connection(
    scheme: str,
    host: str,
    port: int,
    timeout: float,
    addresses: list[tuple[Any, ...]],
) -> http.client.HTTPConnection:
    if scheme == "https":
        return _PinnedHTTPSConnection(host, port, timeout, addresses)
    return _PinnedHTTPConnection(host, port, timeout, addresses)


def _download_url(url: str) -> tuple[bytes, str]:
    current_url = url
    deadline = time.monotonic() + MAX_URL_DURATION_SECONDS
    for redirect_number in range(MAX_URL_REDIRECTS + 1):
        parts, host, port = _validated_url(current_url)
        addresses = _resolve_public_addresses(host, port)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Document download exceeded the time limit.")
        connection = _open_pinned_connection(
            parts.scheme.lower(),
            host,
            port,
            min(URL_SOCKET_TIMEOUT_SECONDS, remaining),
            addresses,
        )
        response: Any = None
        try:
            path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parts.query:
                query = quote(parts.query, safe="/%?:@!$&()*+,;=-._~")
                path = f"{path}?{query}"
            host_header = f"[{host}]" if ":" in host else host
            if port != (443 if parts.scheme.lower() == "https" else 80):
                host_header = f"{host_header}:{port}"
            connection.request(
                "GET",
                path,
                headers={
                    "Host": host_header,
                    "Accept": "*/*",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location:
                    raise ValueError("URL redirect did not include a Location header.")
                if redirect_number >= MAX_URL_REDIRECTS:
                    raise ValueError("Document URL exceeded the redirect limit.")
                current_url = urljoin(current_url, location)
                continue
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(
                    f"Document URL returned HTTP status {response.status}."
                )
            content_length = response.getheader("Content-Length")
            if content_length is not None:
                try:
                    declared_size = int(content_length)
                except ValueError as exc:
                    raise ValueError(
                        "URL response has an invalid Content-Length."
                    ) from exc
                if declared_size < 0 or declared_size > MAX_DOCUMENT_BYTES:
                    raise ValueError(
                        f"URL response exceeds the "
                        f"{MAX_DOCUMENT_BYTES}-byte size limit."
                    )

            body = bytearray()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Document download exceeded the time limit.")
                sock = getattr(connection, "sock", None)
                if sock is not None:
                    sock.settimeout(min(URL_SOCKET_TIMEOUT_SECONDS, remaining))
                data = response.read(min(65536, MAX_DOCUMENT_BYTES + 1 - len(body)))
                if not data:
                    break
                body.extend(data)
                if len(body) > MAX_DOCUMENT_BYTES:
                    raise ValueError(
                        f"URL response exceeds the "
                        f"{MAX_DOCUMENT_BYTES}-byte size limit."
                    )
            return bytes(body), current_url
        except ValueError, RuntimeError, TimeoutError:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise RuntimeError(f"Could not download document URL: {exc}") from exc
        finally:
            if response is not None:
                response.close()
            connection.close()
    raise ValueError("Document URL exceeded the redirect limit.")


def _load_document_source(
    file_path: str | Path | None,
    content: bytes | None,
    filename: str | None,
    url: str | None,
) -> tuple[bytes, str, str]:
    source_count = sum(source is not None for source in (file_path, content, url))
    if source_count != 1:
        raise ValueError("Provide exactly one of file_path, content, or url.")
    if file_path is not None and filename is not None:
        raise ValueError("filename can only be used with content or url.")
    if content is not None and filename is None:
        raise ValueError("filename is required when content is provided.")
    if filename is not None and (not isinstance(filename, str) or not filename.strip()):
        raise ValueError("filename must be a non-empty string.")

    if file_path is not None:
        source_path = Path(file_path)
        source_name = source_path.name
        file_format = _format_name(source_name)
        with source_path.open("rb") as source_file:
            document_content = source_file.read(MAX_DOCUMENT_BYTES + 1)
    elif content is not None:
        if not isinstance(content, bytes):
            raise ValueError("content must be bytes.")
        if filename is None:
            raise ValueError("filename is required when content is provided.")
        source_name = Path(filename).name
        file_format = _format_name(source_name)
        document_content = content
    else:
        if url is None:
            raise ValueError("url is required when file_path and content are omitted.")
        parts, _, _ = _validated_url(url)
        source_name = (
            Path(filename).name
            if filename is not None
            else Path(unquote(parts.path)).name
        )
        if not source_name:
            raise ValueError("A URL without a document filename requires filename.")
        file_format = _format_name(source_name)
        document_content, final_url = _download_url(url)
        if filename is None:
            final_parts, _, _ = _validated_url(final_url)
            final_name = Path(unquote(final_parts.path)).name
            if final_name:
                final_format = _format_name(final_name)
                if final_format != file_format:
                    raise ValueError(
                        "The redirected URL filename has a different document format."
                    )
                source_name = final_name

    if len(document_content) > MAX_DOCUMENT_BYTES:
        raise ValueError(f"Document exceeds the {MAX_DOCUMENT_BYTES}-byte size limit.")
    return document_content, source_name, file_format


def _cache_key(
    document_content: bytes, source_name: str, options: dict[str, Any]
) -> str:
    payload = json.dumps(
        {
            "content_hash": hashlib.sha256(document_content).hexdigest(),
            "filename": source_name,
            "options": options,
        },
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cached_result(key: str) -> dict[str, Any] | None:
    with _DOCUMENT_CACHE_LOCK:
        entry = _DOCUMENT_CACHE.get(key)
        if entry is None:
            return None
        _DOCUMENT_CACHE.move_to_end(key)
        return copy.deepcopy(entry[0])


def _cache_result(key: str, result: dict[str, Any]) -> None:
    global _DOCUMENT_CACHE_SIZE
    result_size = len(json.dumps(result, ensure_ascii=False).encode("utf-8"))
    if result_size > MAX_CACHE_BYTES:
        return
    copied_result = copy.deepcopy(result)
    with _DOCUMENT_CACHE_LOCK:
        previous = _DOCUMENT_CACHE.pop(key, None)
        if previous is not None:
            _DOCUMENT_CACHE_SIZE -= previous[1]
        while _DOCUMENT_CACHE and (
            len(_DOCUMENT_CACHE) >= MAX_CACHE_ENTRIES
            or _DOCUMENT_CACHE_SIZE + result_size > MAX_CACHE_BYTES
        ):
            _, (_, removed_size) = _DOCUMENT_CACHE.popitem(last=False)
            _DOCUMENT_CACHE_SIZE -= removed_size
        _DOCUMENT_CACHE[key] = (copied_result, result_size)
        _DOCUMENT_CACHE_SIZE += result_size


def clear_document_cache() -> None:
    """Clear all successful parse results stored in the in-memory cache."""
    global _DOCUMENT_CACHE_SIZE
    with _DOCUMENT_CACHE_LOCK:
        _DOCUMENT_CACHE.clear()
        _DOCUMENT_CACHE_SIZE = 0


def parse_document(
    file_path: str | Path | None = None,
    *,
    content: bytes | None = None,
    filename: str | None = None,
    url: str | None = None,
    output_format: str = "markdown",
    pages: str = "all",
    extract_tables: bool = True,
    extract_links: bool = True,
    extract_images: bool = False,
    extract_formulas: bool = False,
    extract_notes: bool = False,
    schema: dict[str, Any] | None = None,
    ocr: str = "auto",
    ocr_language: str = "eng",
    chunk_size: int = 512,
    chunk_overlap: int = 50,
    use_cache: bool = False,
) -> dict[str, Any]:
    """Extract a supported document from a bounded local, byte, or HTTP(S) source.

    Args:
        file_path: Path to a local document. Mutually exclusive with content and url.
        content: Document bytes. Requires filename to identify the format.
        filename: Name and extension for byte content or URL input.
        url: Public HTTP(S) document URL. Redirect destinations are revalidated.
        output_format: One of ``markdown``, ``text``, ``json``, ``html``, or ``chunks``.
        pages: PDF page or PPTX slide selector such as ``all``, ``1-5``, ``1,3``,
            or ``last-3``. Other formats only support ``all``.
        extract_tables: Include detected tables in the structured result. Source table
            content may remain in the rendered document content.
        extract_links: Include safe HTTP(S), mailto, and relative links in the result.
        extract_images: Include embedded PDF, DOCX, and selected PPTX images as base64.
        extract_formulas: Extract explicitly delimited LaTeX and XLSX formula
            expressions.
        extract_notes: Include speaker notes for selected PPTX slides.
        schema: Optional field-to-type mapping for conservative labeled-value and
            table-backed array extraction. Each field result includes evidence and an
            unavailable confidence value rather than an uncalibrated score.
        ocr: PDF OCR policy: ``auto`` for sparse pages, ``always``, or ``never``.
        ocr_language: Tesseract language code used for PDF OCR.
        chunk_size: Maximum tokenizer tokens per chunk.
        chunk_overlap: Number of trailing tokens to overlap between chunks.
        use_cache: Reuse a bounded in-memory result cache for warning-free parses.

    Returns:
        A dictionary containing extracted content and metadata, plus requested tables,
        links, images, formulas, schema fields, speaker notes, page-aware chunks, OCR
        page numbers, and parsing warnings when those options are requested.

    Raises:
        ValueError: If an input, format, output option, or page selector is invalid.
        RuntimeError: If chunking is requested but tokenizer data is not cached locally.
        TimeoutError: If a URL download exceeds its time limit.
    """
    if not isinstance(output_format, str) or output_format not in {
        "markdown",
        "text",
        "json",
        "html",
        "chunks",
    }:
        raise ValueError(
            "output_format must be 'markdown', 'text', 'json', 'html', or 'chunks'."
        )
    if not isinstance(use_cache, bool):
        raise ValueError("use_cache must be a boolean.")
    if any(
        not isinstance(option, bool)
        for option in (
            extract_tables,
            extract_links,
            extract_images,
            extract_formulas,
            extract_notes,
        )
    ):
        raise ValueError("Extraction options must be booleans.")
    validated_schema = _validated_schema(schema) if schema is not None else None
    needs_table_extraction = extract_tables or (
        validated_schema is not None
        and any(field_type == "array" for field_type, _ in validated_schema.values())
    )
    if not isinstance(pages, str):
        raise ValueError("pages must be a string.")
    if not isinstance(ocr, str) or ocr not in {"auto", "always", "never"}:
        raise ValueError("ocr must be 'auto', 'always', or 'never'.")
    if not isinstance(ocr_language, str) or not ocr_language.strip():
        raise ValueError("ocr_language must be a non-empty language code.")
    if (
        isinstance(chunk_size, bool)
        or not isinstance(chunk_size, int)
        or chunk_size < 1
    ):
        raise ValueError("chunk_size must be a positive integer.")
    if (
        isinstance(chunk_overlap, bool)
        or not isinstance(chunk_overlap, int)
        or chunk_overlap < 0
        or chunk_overlap >= chunk_size
    ):
        raise ValueError("chunk_overlap must be between 0 and chunk_size - 1.")

    document_content, source_name, file_format = _load_document_source(
        file_path, content, filename, url
    )

    cache_options = {
        "output_format": output_format,
        "pages": pages,
        "extract_tables": extract_tables,
        "extract_links": extract_links,
        "extract_images": extract_images,
        "extract_formulas": extract_formulas,
        "extract_notes": extract_notes,
        "schema": schema,
        "ocr": ocr,
        "ocr_language": ocr_language,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
    }
    cache_key = (
        _cache_key(document_content, source_name, cache_options) if use_cache else None
    )
    if cache_key is not None:
        cached = _cached_result(cache_key)
        if cached is not None:
            return cached

    if file_format not in {"pdf", "pptx"} and pages.strip().lower() != "all":
        raise ValueError("Page selection is only supported for PDF and PPTX documents.")

    tables: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    ocr_pages: list[int] = []
    warnings: list[str] = []
    if file_format == "pdf":
        (
            blocks,
            metadata,
            pages_processed,
            tables,
            links,
            ocr_pages,
            warnings,
        ) = _parse_pdf(
            document_content,
            pages,
            source_name,
            ocr=ocr,
            ocr_language=ocr_language,
            extract_tables=needs_table_extraction,
            extract_links=extract_links,
        )
    elif file_format == "docx":
        blocks, metadata = _parse_docx(document_content, source_name)
        pages_processed = 0
    elif file_format == "xlsx":
        blocks, metadata = _parse_xlsx(document_content, source_name)
        pages_processed = 0
    elif file_format == "pptx":
        blocks, metadata, pages_processed, links = _parse_pptx(
            document_content, source_name, pages, extract_links
        )
        if extract_notes:
            notes, note_warnings = _extract_pptx_notes(document_content, pages)
            warnings.extend(note_warnings)
            blocks.extend(
                _Block(
                    kind="paragraph",
                    text=f"Speaker notes: {note['text']}",
                    page=note["page"],
                    section=f"Slide {note['page']}",
                )
                for note in notes
            )
    elif file_format == "html":
        blocks, metadata, links = _parse_html(document_content, source_name)
        pages_processed = 0
    else:
        blocks, metadata = _parse_simple_format(
            document_content, source_name, file_format
        )
        pages_processed = 0

    if needs_table_extraction and file_format != "pdf":
        tables = _tables_from_blocks(blocks)
    if not extract_links:
        links = []

    images: list[dict[str, Any]] = []
    formulas: list[dict[str, Any]] = []
    if extract_images:
        images, image_warnings = _extract_document_images(
            document_content, file_format, pages
        )
        warnings.extend(image_warnings)
    if extract_formulas:
        formulas, formula_warnings = _extract_document_formulas(
            document_content, file_format, source_name, blocks
        )
        warnings.extend(formula_warnings)
    extracted_fields = (
        _extract_schema_fields(validated_schema, blocks, tables)
        if validated_schema is not None
        else None
    )

    tokenizer = _get_tokenizer() if output_format == "chunks" else None
    chunks: list[dict[str, Any]] = []
    token_count: int | None = None
    if tokenizer is not None:
        chunks, token_count = _chunk_blocks(
            blocks, tokenizer, chunk_size, chunk_overlap, source_name
        )

    content_format = (
        "markdown" if output_format in {"json", "chunks"} else output_format
    )
    rendered_content = _render_blocks(blocks, content_format)
    result: dict[str, Any] = {
        "content": rendered_content,
        "metadata": metadata,
        "pages_processed": pages_processed,
        "ocr_pages": ocr_pages,
        "warnings": warnings,
    }
    if extract_tables:
        result["tables"] = tables
    if extract_links:
        result["links"] = links
    if extract_images:
        result["images"] = images
    if extract_formulas:
        result["formulas"] = formulas
    if extract_notes:
        result["notes"] = notes
    if extracted_fields is not None:
        result["extracted_fields"] = extracted_fields
    if output_format == "chunks":
        result["chunks"] = chunks
        result["token_count"] = token_count
    elif output_format == "json":
        result["content"] = json.dumps(result, ensure_ascii=False)
    if cache_key is not None and not warnings:
        _cache_result(cache_key, result)
    return result


def parse_documents(
    documents: Iterable[Mapping[str, Any] | str | Path], **options: Any
) -> Iterator[dict[str, Any]]:
    """Parse documents lazily and return one isolated success or error per input.

    Args:
        documents: Iterable of parser-option mappings or local path strings/paths.
        **options: Options shared by each call; an individual mapping may override them.

    Yields:
        A dictionary containing ``source``, ``result``, and ``error`` for each input.
    """
    for document in documents:
        if isinstance(document, Mapping):
            document_options = {**options, **document}
            source = (
                document.get("file_path")
                or document.get("url")
                or document.get("filename")
                or "unknown"
            )
        elif isinstance(document, (str, Path)):
            document_options = {**options, "file_path": document}
            source = document
        else:
            document_options = options
            source = "unknown"
        try:
            result = parse_document(**document_options)
        except Exception as exc:
            yield {
                "source": str(source),
                "result": None,
                "error": f"{type(exc).__name__}: {exc}",
            }
        else:
            yield {"source": str(source), "result": result, "error": None}


def iter_document_pages(
    file_path: str | Path | None = None,
    *,
    content: bytes | None = None,
    filename: str | None = None,
    url: str | None = None,
    pages: str = "all",
    **options: Any,
) -> Iterator[dict[str, Any]]:
    """Yield one PDF page or PPTX slide parse result at a time.

    The source is loaded once and kept as bytes for the iterator lifetime. Individual
    page results are yielded in the requested order; a page-level failure is returned
    in that item's ``error`` field without stopping subsequent pages.

    Args:
        file_path: Path to a local document. Mutually exclusive with content and url.
        content: Document bytes. Requires filename to identify the format.
        filename: Name and extension for byte content or URL input.
        url: Public HTTP(S) document URL.
        pages: PDF page or PPTX slide selector.
        **options: Options forwarded to ``parse_document`` for each page.

    Yields:
        A dictionary containing the one-based ``page``, its ``result``, and ``error``.

    Raises:
        ValueError: If the source or page selector is invalid or the format is not
            PDF or PPTX.
    """
    if not isinstance(pages, str):
        raise ValueError("pages must be a string.")
    document_content, source_name, file_format = _load_document_source(
        file_path, content, filename, url
    )
    if file_format == "pdf":
        with fitz.open(stream=document_content, filetype="pdf") as document:
            selected_pages = _parse_page_selection(pages, len(document))
    elif file_format == "pptx":
        presentation = Presentation(io.BytesIO(document_content))
        selected_pages = _parse_page_selection(pages, len(presentation.slides))
    else:
        raise ValueError("Page iteration is only supported for PDF and PPTX documents.")

    for page_number in selected_pages:
        try:
            result = parse_document(
                content=document_content,
                filename=source_name,
                pages=str(page_number),
                **options,
            )
        except Exception as exc:
            yield {
                "page": page_number,
                "result": None,
                "error": f"{type(exc).__name__}: {exc}",
            }
        else:
            yield {"page": page_number, "result": result, "error": None}
