import io
import socket
from typing import Any

import pymupdf
import pytest

from src.services import document_parser
from src.services.document_parser import (
    clear_document_cache,
    iter_document_pages,
    parse_document,
    parse_documents,
)


def _pdf_bytes() -> bytes:
    document = pymupdf.open()
    for text in ("First page content.", "Middle page content.", "Last page content."):
        page = document.new_page()
        page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


class _Response:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None):
        self.status = status
        self.headers = headers or {}
        self._body = io.BytesIO(body)
        self.closed = False

    def getheader(self, name: str) -> str | None:
        return self.headers.get(name)

    def read(self, size: int = -1) -> bytes:
        return self._body.read(size)

    def close(self) -> None:
        self.closed = True


class _Connection:
    def __init__(self, response: _Response):
        self.response = response
        self.request_args: tuple[Any, ...] | None = None
        self.closed = False
        self.sock = None

    def request(self, *args: Any, **kwargs: Any) -> None:
        self.request_args = (*args, kwargs)

    def getresponse(self) -> _Response:
        return self.response

    def close(self) -> None:
        self.closed = True


def test_url_input_accepts_public_http_bytes_without_proxy(monkeypatch: Any) -> None:
    """Fetch HTTP content through the parser's bounded, explicit connection path."""
    content = b"Fetched text"
    response = _Response(200, content, {"Content-Length": str(len(content))})
    connection = _Connection(response)
    opened: list[tuple[Any, ...]] = []

    def open_connection(*args: Any) -> _Connection:
        opened.append(args)
        return connection

    monkeypatch.setattr(
        document_parser,
        "_resolve_public_addresses",
        lambda *_: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("8.8.8.8", 443),
            )
        ],
    )
    monkeypatch.setattr(document_parser, "_open_pinned_connection", open_connection)

    parsed = parse_document(url="https://docs.example/research.txt")

    assert parsed["content"] == "Fetched text"
    assert parsed["metadata"]["file_format"] == "txt"
    assert parsed["metadata"]["file_size_bytes"] == len(content)
    assert len(opened) == 1
    assert response.closed
    assert connection.closed


@pytest.mark.parametrize(
    "sources",
    [
        {"file_path": "input.txt", "content": b"data", "filename": "input.txt"},
        {"file_path": "input.txt", "url": "https://docs.example/input.txt"},
        {
            "content": b"data",
            "filename": "input.txt",
            "url": "https://docs.example/input.txt",
        },
    ],
)
def test_document_source_requires_exactly_one_input(sources: dict[str, Any]) -> None:
    """Reject ambiguous combinations of local, byte, and URL inputs."""
    with pytest.raises(ValueError, match="exactly one"):
        parse_document(**sources)


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("file:///private/document.txt", "HTTP or HTTPS"),
        ("https://user:password@docs.example/document.txt", "credentials"),
    ],
)
def test_url_input_rejects_unsupported_schemes_and_credentials(
    url: str, message: str
) -> None:
    """Reject local-file URLs and credential-bearing URLs before networking."""
    with pytest.raises(ValueError, match=message):
        parse_document(url=url)


def test_url_redirect_to_private_address_is_rejected(monkeypatch: Any) -> None:
    """Revalidate each redirect destination before opening its connection."""
    responses = [_Response(302, b"", {"Location": "http://127.0.0.1/private.txt"})]
    opened: list[str] = []
    public_info = (
        socket.AF_INET,
        socket.SOCK_STREAM,
        socket.IPPROTO_TCP,
        "",
        ("8.8.8.8", 80),
    )
    private_info = (
        socket.AF_INET,
        socket.SOCK_STREAM,
        socket.IPPROTO_TCP,
        "",
        ("127.0.0.1", 80),
    )

    def getaddrinfo(host: str, port: int, **kwargs: Any) -> list[tuple[Any, ...]]:
        del port, kwargs
        return [private_info if host == "127.0.0.1" else public_info]

    def open_connection(*args: Any) -> _Connection:
        opened.append(args[1])
        return _Connection(responses.pop(0))

    monkeypatch.setattr(document_parser.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(document_parser, "_open_pinned_connection", open_connection)

    with pytest.raises(ValueError, match="non-public"):
        parse_document(url="http://docs.example/source.txt")

    assert opened == ["docs.example"]


def test_rejects_non_public_dns_answers(monkeypatch: Any) -> None:
    """Reject private addresses even when returned by a public-looking hostname."""
    private_info = (
        socket.AF_INET,
        socket.SOCK_STREAM,
        socket.IPPROTO_TCP,
        "",
        ("10.0.0.5", 80),
    )
    monkeypatch.setattr(
        document_parser.socket, "getaddrinfo", lambda *args, **kwargs: [private_info]
    )

    with pytest.raises(ValueError, match="non-public"):
        document_parser._resolve_public_addresses("public.example", 80)


def test_url_download_enforces_maximum_bytes(monkeypatch: Any) -> None:
    """Stop a response whose declared or streamed body exceeds the source limit."""
    monkeypatch.setattr(document_parser, "MAX_DOCUMENT_BYTES", 4)
    response = _Response(200, b"12345")
    monkeypatch.setattr(
        document_parser,
        "_resolve_public_addresses",
        lambda *_: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("8.8.8.8", 80),
            )
        ],
    )
    monkeypatch.setattr(
        document_parser,
        "_open_pinned_connection",
        lambda *args: _Connection(response),
    )

    with pytest.raises(ValueError, match="size limit"):
        parse_document(url="http://docs.example/note.txt")


def test_local_and_in_memory_inputs_are_size_bounded(
    monkeypatch: Any, tmp_path: Any
) -> None:
    """Apply one maximum source size to both local paths and raw byte inputs."""
    monkeypatch.setattr(document_parser, "MAX_DOCUMENT_BYTES", 4)
    path = tmp_path / "large.txt"
    path.write_bytes(b"12345")

    with pytest.raises(ValueError, match="size limit"):
        parse_document(file_path=path)
    with pytest.raises(ValueError, match="size limit"):
        parse_document(content=b"12345", filename="large.txt")


def test_cache_returns_isolated_copies_and_keys_by_options() -> None:
    """Cache only opt-in successful parses and protect cached data from callers."""
    clear_document_cache()
    first = parse_document(content=b"Value: one", filename="record.txt", use_cache=True)
    first["metadata"]["title"] = "mutated"

    repeated = parse_document(
        content=b"Value: one", filename="record.txt", use_cache=True
    )
    links_omitted = parse_document(
        content=b"Value: one",
        filename="record.txt",
        use_cache=True,
        extract_links=False,
    )

    assert repeated["metadata"]["title"] == "record"
    assert "links" not in links_omitted


def test_cache_does_not_store_results_with_warnings(monkeypatch: Any) -> None:
    """A transient OCR warning must not become a permanent cached result."""
    clear_document_cache()
    calls: list[int] = []
    original = document_parser._parse_pdf

    def parse_with_warning(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        result = original(*args, **kwargs)
        result[-1].append("transient")
        return result

    monkeypatch.setattr(document_parser, "_parse_pdf", parse_with_warning)
    for _ in range(2):
        parse_document(
            content=_pdf_bytes(),
            filename="retry.pdf",
            ocr="never",
            use_cache=True,
            extract_tables=False,
            extract_links=False,
        )

    assert len(calls) == 2


def test_batch_parser_is_lazy_and_reports_each_item_error() -> None:
    """Yield batch results on demand while isolating invalid-document failures."""
    consumed: list[int] = []

    def documents() -> Any:
        consumed.append(1)
        yield {"content": b"First", "filename": "first.txt"}
        yield {"content": b"Bad", "filename": "unsupported.bin"}
        yield {"content": b"Last", "filename": "last.txt"}

    results = parse_documents(documents())
    assert consumed == []

    first = next(results)
    second = next(results)
    third = next(results)

    assert first["result"]["content"] == "First"
    assert first["error"] is None
    assert second["result"] is None
    assert "Unsupported document format" in second["error"]
    assert third["result"]["content"] == "Last"


def test_page_iterator_yields_selected_pages_in_order() -> None:
    """Yield one complete result for each requested PDF page in source order."""
    pages = list(
        iter_document_pages(
            content=_pdf_bytes(), filename="pages.pdf", pages="3,1", ocr="never"
        )
    )

    assert [item["page"] for item in pages] == [1, 3]
    assert [item["result"]["pages_processed"] for item in pages] == [1, 1]
    assert "First page content." in pages[0]["result"]["content"]
    assert "Last page content." in pages[1]["result"]["content"]
    assert all(item["error"] is None for item in pages)


def test_failed_pdf_page_is_reported_without_losing_other_pages(
    monkeypatch: Any,
) -> None:
    """Keep successful page text when a single page's native extraction fails."""
    original = document_parser._extract_pdf_page_text

    def fail_middle_page(page: pymupdf.Page) -> str:
        if page.number == 1:
            raise RuntimeError("damaged page")
        return original(page)

    monkeypatch.setattr(document_parser, "_extract_pdf_page_text", fail_middle_page)

    parsed = parse_document(
        content=_pdf_bytes(),
        filename="damaged.pdf",
        ocr="never",
        extract_tables=False,
        extract_links=False,
    )

    assert "First page content." in parsed["content"]
    assert "Last page content." in parsed["content"]
    assert "Middle page content." not in parsed["content"]
    assert parsed["pages_processed"] == 3
    assert parsed["warnings"] == [
        "Page extraction failed on page 2: RuntimeError: damaged page"
    ]


def test_pdf_link_extraction_failure_does_not_discard_page_text(
    monkeypatch: Any,
) -> None:
    """Recover page text and continue after one page's link extraction fails."""
    original = document_parser._extract_pdf_page_links

    def fail_middle_page(page: pymupdf.Page) -> list[dict[str, Any]]:
        if page.number == 1:
            raise RuntimeError("link backend failed")
        return original(page)

    monkeypatch.setattr(document_parser, "_extract_pdf_page_links", fail_middle_page)

    parsed = parse_document(
        content=_pdf_bytes(),
        filename="links.pdf",
        ocr="never",
        extract_tables=False,
    )

    assert "First page content." in parsed["content"]
    assert "Middle page content." in parsed["content"]
    assert "Last page content." in parsed["content"]
    assert parsed["warnings"] == [
        "Link extraction failed on page 2: RuntimeError: link backend failed"
    ]


def test_pdf_page_iterator_reports_page_errors_independently(monkeypatch: Any) -> None:
    """A page-specific parse error does not stop later streamed page results."""
    original = document_parser._extract_pdf_page_text

    def fail_first_page(page: pymupdf.Page) -> str:
        if page.number == 0:
            raise RuntimeError("damaged page")
        return original(page)

    monkeypatch.setattr(document_parser, "_extract_pdf_page_text", fail_first_page)
    pages = list(
        iter_document_pages(
            content=_pdf_bytes(),
            filename="pages.pdf",
            ocr="never",
            extract_tables=False,
            extract_links=False,
        )
    )

    assert [item["page"] for item in pages] == [1, 2, 3]
    assert pages[0]["error"] is None
    assert "damaged page" in pages[0]["result"]["warnings"][0]
    assert "Middle page content." in pages[1]["result"]["content"]
