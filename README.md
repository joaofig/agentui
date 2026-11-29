# agentui

A browser-based AI agent application built with NiceGUI, Haystack, PostgreSQL, and OpenAI-compatible models.

## Features

- Streamed chat with current-time, Mojeek web-search, knowledge-base, and skill
  tools.
- Per-user chat threads in a sidebar next to the chat, persisted to PostgreSQL
  after each agent reply and restored when selected.
- Organization-scoped document and skill management. Admin users also see the Admin tab.
- PostgreSQL storage for accounts, documents, document chunks, and skills, with
  pgvector embeddings and PostgreSQL full-text search.
- Original documents can be downloaded, and thumbnails can be rendered for
  PDFs, Microsoft Office formats, and OpenDocument formats.
- Login with a five-minute inactivity timeout.

## Requirements

- Python 3.14 or newer and [`uv`](https://docs.astral.sh/uv/).
- PostgreSQL with the `pgvector` extension available.
- An OpenAI-compatible API key and, optionally, a compatible API base URL.
- A Mojeek Search API key for the agent's web-search tool.
- LibreOffice Writer, Calc, and Impress to render Office and OpenDocument
  thumbnails. PDF thumbnails use PyMuPDF and do not require LibreOffice.

The repository's `Dockerfile` uses Python 3.14, matching the version declared in
`pyproject.toml`.

## RAG document chunks

`db/postgres/create_table.sql` enables pgvector and creates a custom
`rag_doc_chunk` table. Each chunk references a document and organization and
stores its start and end pages (`page_ini`, `page_end`), ordinal, text, word
count, 1536-dimensional embedding, generated text-search vector, and creation
audit fields. Chunks are deleted with their document. It is not a Haystack
`PgvectorDocumentStore` table.

During indexing, PDF paragraphs are extracted and merged into chunks of at least
100 words (possibly spanning pages), and the merged chunks are embedded in a
single batch request.

## Chat threads

`chat_thread` stores one row per conversation, keyed by user, with the full
Haystack message history serialized as JSON in the `content` (`jsonb`) column.
The thread list shows the current user's threads, newest first.

The current indexing implementation extracts and indexes PDF content only.
Office and OpenDocument uploads can be stored but are not indexed for search.
The agent's knowledge-base tools provide hybrid vector and PostgreSQL full-text
search, with keyword-only fallback if embedding generation or hybrid search
fails, and can list indexed documents and retrieve a document's chunks.

## Configuration

Set these environment variables in your shell or a `.env` file in the project root:

| Variable | Required | Default / purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | Yes | API key used by the chat and embedding clients. |
| `OPENAI_API_URL` | No | Base URL for the OpenAI-compatible API. |
| `AGENT_CHAT_MODEL` | No | Chat model; defaults to `Qwen/Qwen3.8-27B`. |
| `MOJEEK_API_KEY` | Yes for web search | API key for the configured Mojeek web-search tool. |
| `POSTGRES_URL` | One connection option required | Full PostgreSQL connection URL. Alternatively, set `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`; `POSTGRES_HOST` defaults to `localhost` and `POSTGRES_PORT` to `5432`. |
| `AGENT_EMBED_MODEL` | No | Embedding model; falls back to `EMBEDDING_MODEL`, then `qwen3-embedding-8b`. |
| `AGENT_EMBED_DIM` | No | Embedding dimension; falls back to `EMBEDDING_DIM`, then `1536`. Must match the database vector column. |
| `PORT` | No | HTTP port; defaults to `8080`. |

The schema declares `rag_doc_chunk.embedding` as `vector(1536)`. If you change
the embedding dimension, update the schema to match the model output as well.

## Setup and run

1. Create a PostgreSQL database with `pgvector` available and configure the
   variables described above. For example, when using a connection URL, set
   `POSTGRES_URL`.
2. **Only for a new, disposable database**, apply the schema:

   ```sh
   psql "$POSTGRES_URL" -f db/postgres/create_table.sql
   ```

   **Warning:** this script drops and recreates several tables with `CASCADE`;
   it deletes existing application data. Back up any database you intend to
   keep, and do not run this as a routine migration.
3. Install the project and start the application:

   ```sh
   uv sync
   uv run main.py
   ```

4. Open `http://localhost:8080`. The schema seeds an `admin` account with the
   password `ai-agent`; change this password before exposing the application
   beyond a local test environment.

## Current limitations

- The chat thread sidebar's **New** button and **Delete** context-menu item are
  not yet handled by its view model, so they currently have no effect.
- A thread's title is taken from its first message, which is the system prompt,
  so all threads currently share the same title.

- The Skills tab stores skill descriptions and instructions, but the chat's
  in-memory skill store currently loads only the description as skill content;
  bundled skill files are not available to the chat agent.
- Document indexing currently supports PDFs only. Uploading other supported
  formats stores the file for document management and thumbnail rendering, not
  knowledge-base search.

## Tests

```sh
uv run pytest
```

## Document downloads and thumbnails

`GET /api/organizations/{org_id}/rag-documents/{rag_doc_id}/download` returns the
original document as a download, using its stored filename and media type. The
agent uses this route when citing local knowledge-base documents.

`GET /api/organizations/{org_id}/rag-documents/{rag_doc_id}/thumbnail` renders the
first page of a supported PDF, Microsoft Office, or OpenDocument file as an image.
The default response is a 64-by-64 JPEG; `format=png` selects PNG, and `width` and
`height` independently set the output canvas dimensions (each from 1 to 1024 pixels).

For example,
`/api/organizations/1/rag-documents/42/thumbnail?format=png&width=128&height=96`
returns a padded 128-by-96 PNG. LibreOffice Writer, Calc, and Impress must be
installed for Office and OpenDocument conversions; PDF thumbnails use PyMuPDF.
