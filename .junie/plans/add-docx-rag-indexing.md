---
sessionId: session-261204-095327-10er
---

# Requirements

### Goal
Extend `RagService.index_document` to index `.docx` files using the same paragraph normalization, 20-character minimum, chunk merging, embedding, and storage behavior as PDFs.

### Scope
- Support the canonical DOCX MIME type already assigned by `RagDocumentDialog`.
- Index body paragraphs in document order, including headings represented as paragraphs. Ignore empty or short paragraphs as in PDF extraction.
- Preserve existing PDF behavior, endpoint contracts, and unsupported-format behavior.
- Do not add support for legacy `.doc`, tables, headers, footers, images, text boxes, tracked changes, or accurate Word pagination in this phase.
- Fail without embedding or inserting chunks when DOCX content is missing, malformed, or has no eligible paragraphs.

### Pagination limitation
DOCX does not provide reliable rendered page numbers through the selected parser. Store `0` for each chunk’s start and end page; the current repository consequently stores document `page_count` as `0`, and existing formatted results display `0/0`. These values mean unknown, not an actual page or page count.

# Technical Design

### Current implementation
`src/services/rag_service.py` dispatches PDF content to `_index_pdf`; `src/services/pdf.py` extracts cleaned text blocks, and `merge_chunks`, `embed_texts_async`, and `RagDocumentChunkRepository.insert` produce searchable chunks. `src/views/dialogs/rag_document_dialog.py` already accepts DOCX and supplies `application/vnd.openxmlformats-officedocument.wordprocessingml.document`.

### Key decisions
- Select [`python-docx`](https://python-docx.readthedocs.io/en/latest/api/document.html) `>=1.2.0`: `docx.Document` reads a byte stream and exposes ordered body paragraphs without installing LibreOffice or relying on a commercial PyMuPDF Office license. Its `lxml` and `typing-extensions` dependencies are transitive; verify dependency resolution and Python 3.14 compatibility during implementation. Obtain explicit dependency approval before adding it with `uv add`.
- Extract DOCX paragraphs in a worker via `asyncio.to_thread` so synchronous parsing does not block the async indexing method. Use `io.BytesIO` rather than temporary files.
- Reuse the existing paragraph-to-chunk and downstream indexing logic for both formats; preserve the current `merge_chunks` behavior rather than redesigning it.
- Keep existing integer chunk page fields and nullable document schema unchanged; use `0` as the DOCX unknown-page sentinel. `RagDocumentChunkRepository.insert` derives the stored page count from the maximum chunk page, so it remains `0` for DOCX.

### Contracts
- `extract_docx_paragraphs(content: bytes, min_chars: int = 20) -> list[dict[str, int | str]]`: open the stream with `docx.Document`, process `document.paragraphs` in order with `clean_block`, filter using the PDF threshold, and emit `{"page": 0, "text": cleaned_text}` records.
- Dispatch only the canonical DOCX media type to the new extractor; keep the public `index_document(document: RagDocumentDTO) -> None` signature. Reject missing or invalid DOCX bytes and raise a clear `ValueError` for a valid file without eligible paragraphs, before embedding or insertion. Preserve the PDF empty-input behavior.

### File structure
- Modify `pyproject.toml` and `uv.lock`: add the approved parser using `uv add`.
- Add `src/services/docx.py`: typed, documented synchronous paragraph extraction.
- Modify `src/services/rag_service.py`: DOCX dispatch, offloaded parsing, and shared chunk/indexing logic.
- Add `tests/test_docx.py` and `tests/test_rag_service.py`: extraction and service-level tests using in-memory documents and mocks.

### Flow
```mermaid
graph LR
    A[index_document] --> B[PDF extractor]
    A --> C[DOCX extractor]
    B --> D[Chunk and merge]
    C --> D
    D --> E[Async embeddings]
    E --> F[Chunk repository]
```

### Risks
`python-docx` does not extract text from tables or other non-body locations through `document.paragraphs`; this is an explicit scope limitation. Filtering short paragraphs can omit headings, matching the existing PDF policy. The existing background indexing caller reports exceptions through its current mechanism; this plan does not redesign status or error UI.

# Testing

### Automated validation
- Generate DOCX documents in memory and verify paragraph order, Unicode, whitespace normalization, the 20-character cutoff, and empty paragraph filtering. Confirm table and header text are excluded.
- With mocked embeddings and repository, verify canonical MIME dispatch, merged chunk content and ordinals, document and organization IDs, word counts, embedding assignment, and unknown page metadata; assert missing, malformed, and no-eligible-paragraph files never embed or insert.
- Regression-test PDF dispatch, existing merge behavior, unsupported MIME types, and unchanged repository interactions; verify DOCX parsing is offloaded from the event loop.
- Run relevant tests and the existing suite, then `uv run ruff format --check` and `uv run ruff check`; update public docstrings and preserve existing tests.

# Delivery Steps

### ✓ Step 1: Implement DOCX paragraph extraction
DOCX bytes can be converted into ordered, normalized paragraph records matching the PDF extractor’s contract.

- After explicit approval, add `python-docx` with `uv add` and update `pyproject.toml` and `uv.lock`.
- Add `src/services/docx.py` with in-memory parsing, `clean_block`, the existing 20-character threshold, and unknown-page sentinel `0`.
- Add extraction tests using generated DOCX documents, including ordering, Unicode, whitespace, short text, and excluded content.

### ✓ Step 2: Integrate DOCX into the shared indexing path
`RagService.index_document` indexes DOCX paragraphs through the existing chunk, embedding, and persistence flow while preserving PDF behavior.

- Add canonical DOCX MIME dispatch and offload synchronous extraction with `asyncio.to_thread`.
- Share paragraph-to-chunk, merge, embedding, and insertion logic with the PDF path without changing existing merge semantics.
- Fail cleanly for missing, malformed, or textless DOCX documents before embedding or insertion; preserve the existing unsupported-format behavior.
- Add mocked async service tests and PDF regression coverage, then run the test suite and Ruff quality gates; update public docstrings.

## PPTX Extension

### Goal
Index each extractable PowerPoint slide as one searchable chunk while preserving PDF and DOCX indexing behavior.

### Scope and behavior
- Dispatch only the canonical PPTX MIME type, `application/vnd.openxmlformats-officedocument.presentationml.presentation`.
- Extract normalized text from text shapes, grouped shapes, and table cells in slide order. Keep short text, skip empty slides, and preserve original one-based slide numbers.
- Do not merge slides. Each nonempty slide is one chunk and one embedding input.
- Store the actual presentation slide count, including trailing empty slides, as the document page count. Use existing page fields for one-based slide numbers.
- Reject missing, malformed, or wholly textless presentations before embedding or inserting. Exclude notes, images, charts, masters, and unsupported objects.

### Technical decisions
- Add the user-approved `python-pptx` dependency through `uv add`; parse in memory using `io.BytesIO` and `asyncio.to_thread`.
- Add `src/services/pptx.py` for typed slide extraction and its tests.
- Pass an optional explicit page count to chunk insertion for PPTX only; preserve repository defaults for PDF and DOCX.
- Add service and repository tests for slide ordering, separate chunks, skipped slide numbers, explicit page count, errors, and regressions.

### ✓ Step 3: Add PPTX extraction support
PPTX presentations can be parsed in memory into ordered records for nonempty slides, retaining each slide's original number and the total slide count.

- Add `python-pptx` with `uv add` and update `pyproject.toml` and `uv.lock`.
- Add `src/services/pptx.py` to extract normalized text from text shapes, nested groups, and table cells, with one record per nonempty slide.
- Add `tests/test_pptx.py` for ordering, Unicode, whitespace, tables, groups, blank slides, and excluded notes.

### ✓ Step 4: Integrate PPTX slide indexing
`RagService.index_document` indexes each nonempty slide separately and preserves the total presentation slide count without changing existing format behavior.

- Add canonical MIME dispatch, offload parsing, and explicit missing/invalid/textless PPTX errors.
- Reuse the embedding and insertion flow, but do not merge slide chunks; preserve slide numbers and total count including blank slides.
- Extend repository insertion with an optional page-count override while preserving defaults for other formats.
- Add service and repository tests for metadata, error cases, worker-thread parsing, and PDF/DOCX regressions.

### ✓ Step 5: Validate and stage PPTX changes
The PPTX extension and regressions pass targeted and full validation, and only task changes are staged for review.

- Run targeted tests, the complete test suite, `uv run ruff format --check`, and `uv run ruff check`.
- Review the diff and stage only PPTX task changes without disturbing existing staged or unstaged work.

## EPUB Extension

### Goal
Index EPUB books as independently searchable reading-order spine sections while preserving PDF, DOCX, and PPTX behavior.

### Scope and behavior
- Dispatch only the canonical EPUB MIME type, `application/epub+zip`.
- Extract normalized text from each spine section in reading order. Keep short text, skip empty sections, and preserve each section's original one-based spine position.
- Do not merge sections. Each nonempty spine section is one chunk and one embedding input.
- Store the total spine entry count, including empty entries, in document page-count metadata. Chunk page fields represent spine positions, not rendered page numbers.
- Reject missing, malformed, or wholly textless EPUBs before embedding or insertion. Do not index non-spine resources.

### Technical decisions
- Add the user-approved EbookLib parser through `uv add`; parse from bytes in memory and offload synchronous parsing with `asyncio.to_thread`.
- Add `src/services/epub.py` for typed EPUB spine extraction and tests; reuse existing text normalization and explicit page-count insertion support.
- Add service tests for separate section chunks, skipped positions, total spine count, errors, worker-thread parsing, and existing-format regressions.

### ✓ Step 6: Add EPUB spine extraction support
EPUB bytes can be parsed into ordered text records for nonempty spine sections, retaining each section's original position and the total spine entry count.

- After explicit approval, add EbookLib with `uv add` and update `pyproject.toml` and `uv.lock`.
- Add `src/services/epub.py` for in-memory parsing, reading-order traversal, and normalized text extraction from HTML sections.
- Add `tests/test_epub.py` for spine order, Unicode, inline and block HTML, ignored script/style content, empty sections, and excluded non-spine resources.

### ✓ Step 7: Integrate EPUB section indexing and validate
`RagService.index_document` indexes each nonempty EPUB spine section separately and stores the complete spine count without changing existing format behavior.

- Add canonical EPUB dispatch, offload parsing, and clear missing/invalid/textless EPUB errors.
- Reuse embedding and insertion logic without merging sections; preserve spine positions and total entry count including empty sections.
- Add service tests for metadata, error cases, worker-thread parsing, and PDF/DOCX/PPTX regressions.
- Run targeted tests, the complete test suite, `uv run ruff format --check`, and `uv run ruff check`; stage only EPUB task changes.

### ✓ Step 8: Final validation and stage EPUB changes
The EPUB extension and regression coverage pass full validation, and only task changes are staged for review.

- Run the complete test suite, `uv run ruff format --check`, and `uv run ruff check`.
- Review staged and unstaged diffs; stage only EPUB task changes without disturbing existing changes.

## LibreOffice Extension

### Goal
Index LibreOffice Writer (`.odt`) body paragraphs and Impress (`.odp`) slides while preserving existing PDF, DOCX, PPTX, and EPUB behavior.

### Scope and behavior
- Dispatch only the canonical OpenDocument text and presentation MIME types: `application/vnd.oasis.opendocument.text` and `application/vnd.oasis.opendocument.presentation`.
- For ODT, extract ordered body paragraphs, normalize with `clean_block`, ignore empty and under-20-character paragraphs, and reuse existing chunk merging and unknown-page sentinel `0`.
- For ODP, create one chunk per nonempty slide, preserve original one-based slide positions, and include all slides (including blank slides) in the page count.
- Reject missing, malformed, MIME-mismatched, or wholly textless documents before embedding or insertion. Exclude ODT tables and non-body content; exclude ODP notes and embedded object content.

### Technical decisions
- Parse OpenDocument ZIP/XML in memory using the Python standard library; do not add a dependency.
- Offload synchronous archive/XML parsing using `asyncio.to_thread`.
- Add `src/services/opendocument.py` for typed ODT paragraph and ODP slide extraction; reuse existing text normalization and explicit page-count insertion support.
- Update the dialog's extension-to-MIME mapping and cover extraction, service indexing, and upload behavior with tests.

### ✓ Step 9: Add OpenDocument extraction support
ODT and ODP bytes can be parsed in memory into ordered normalized paragraph or slide records with the required metadata.

- Add `src/services/opendocument.py` using safe in-memory ZIP/XML parsing and standard-library-only dependencies.
- Add `tests/test_opendocument.py` for Writer ordering, normalization, cutoff and exclusions, and Impress text order, shapes/groups/tables, empty slides and slide count.

### ✓ Step 10: Integrate OpenDocument indexing and validate
`RagService.index_document` indexes ODT and ODP files with the established paragraph and slide workflows without regressions to existing formats.

- Add canonical MIME dispatch, worker-thread parsing, validation, and upload extension mappings.
- Reuse paragraph merging for ODT and separate slide chunks with full slide counts for ODP.
- Add service and upload tests for metadata, error cases, worker-thread parsing, and existing-format regressions.
- Run targeted tests, full suite, `uv run ruff format --check`, and `uv run ruff check`; stage only task changes.