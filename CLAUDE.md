# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

## Commands

```sh
uv sync                                   # needs ../nicemvvm and ../mojeek-haystack checked out (editable path sources)
uv run main.py                            # app on http://localhost:8080 (PORT overrides); reads .env
uv run pytest                             # unit tests (no database needed)
uv run pytest tests/test_skill_repository.py::SkillRepositoryTests::test_save_inserts_and_returns_generated_skill_id   # single test
uv run ruff format && uv run ruff check   # quality gates
uv run evaluate_rag.py --org-id 1         # bulk RAG evaluation, outside the web app
```

- `make check` runs bare `ruff check .`, not via `uv`; use the `uv run` form for the gate.
- `tests/integration_rag_doc_chunk.py` is not collected by default (no `test_` prefix). It needs a real
  pgvector database: `RAG_DOC_CHUNK_TEST_CONNECTION_STRING=... uv run pytest tests/integration_rag_doc_chunk.py`.
- `db/postgres/NN_*.sql` are applied in numeric order and **drop and recreate** tables with `CASCADE` and seed
  data (`admin` / `ai-agent`). The embedding column is 1536-dimensional and must match `AGENT_EMBED_DIM`.

## Architecture

NiceGUI web app with an MVVM layering built on the author's `nicemvvm` library. A request flows
View → ViewModel → Model → Repository → PostgreSQL:

- **`src/views/`**: NiceGUI components that subclass `nicemvvm` `View`. They read state with `self.vm.get(...)`
  and trigger actions with `await self.vm.call("<msg>", **kwargs)`. They never touch repositories directly.
- **`src/viewmodels/`**: `@binding.bindable_dataclass` subclasses of `nicemvvm` `ViewModel`. Actions are dispatched in
  `_on_call(msg, **kwargs)` with a `match` statement. Cross-component updates use messenger channels
  (`self.subscribe(channel="skill_list", message="load", ...)`). List VMs keep rows in a `GridList` of
  `dto.to_dict()` dicts. Use the `generate-viewmodel` skill for new ones. Its canonical reference is
  `rag_evaluation_case*.py`, not the older `user_account*` or `skill*` files.
- **`src/models/`**: Thin domain wrappers that delegate to a repository.
- **`src/dtos/`**: Pydantic DTOs with `BaseDTO` and `ReadOnlyDTO` audit fields (`log_change`, `to_dict`, `from_dict`).
  `src/dtos/README.md` documents every field.
- **`src/repositories/postgres/`**: Async psycopg repositories on `PostgresRepositoryAsync` (`base.py`). Connections
  come from the singleton `PostgresPool` (`pool.py`), which `main.py` opens and closes on app startup and shutdown.
  Code running under `run.cpu_bound` executes in worker processes without the pool, so it must use the sync
  helpers (`connect_postgres_sync`) instead.
- **`src/services/`**: `ChatAgent` builds a Haystack `Agent` (an OpenAI-compatible generator with tools for Mojeek
  search, time, Monty Python execution, a skill store, and RAG lookup) and streams replies. `RagService` handles
  ingestion (per-format extractors `pdf.py`, `docx.py`, `pptx.py`, `epub.py`, `opendocument.py`, `text.py` →
  chunks → embeddings) and hybrid vector plus full-text search over `rag_doc_chunk`.
- **`src/routes/`**: Plain FastAPI router for org-scoped document download and thumbnails. Office thumbnails need
  LibreOffice.
- **`main.py`**: Contains the auth middleware, which redirects to `/login` unless the session is authenticated and was
  active within 5 minutes, plus the login and password-change flow and page registration. Current user and org come
  from `app.storage.user` (see `src/services/user.py`).

Most data is scoped by `org_id`, and many UI paths still default it to `1`.

## Tests

Tests are `unittest.TestCase` classes run under pytest, with `pythonpath = [".", "src"]`. Repository tests
replace the connection with hand-written fake async cursors and `AsyncMock` rather than a real database.
Follow that pattern for new repository tests.
