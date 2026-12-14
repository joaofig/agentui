# AgentUI

AgentUI is a NiceGUI web application for authenticated AI chat, document-backed research, reusable skills, and RAG evaluation-case management. Chat conversations, user accounts, skills, document knowledge, and evaluation cases are persisted in PostgreSQL; the schema and repositories also support evaluation executions and metrics, while the current evaluation UI manages cases only. The agent can combine web search, Python execution, and the local document index when answering questions.

## Requirements

- Python 3.14 or newer
- [`uv`](https://docs.astral.sh/uv/)
- Docker or Podman
- An OpenAI-compatible chat and embedding service for AI features
- A Mojeek API key for web search
- The sibling `nicemvvm` and `mojeek-haystack` checkouts described below

## Development setup

### Install the project

`pyproject.toml` configures `nicemvvm` and `mojeek-haystack` as editable local dependencies at `../nicemvvm` and `../mojeek-haystack`. From the AgentUI repository root, clone or otherwise make both projects available at those sibling paths, then sync the environment:

```sh
git clone https://github.com/joaofig/nicemvvm.git ../nicemvvm
git clone https://github.com/joaofig/mojeek-haystack.git ../mojeek-haystack
uv sync
```

If either sibling checkout already exists, skip its clone command. Run application and test commands from this repository root.

### Start PostgreSQL in a container

The database schema requires the `vector` extension. Start a PostgreSQL 17 image that includes pgvector and retain its data in a named Docker volume:

```sh
docker run --name agentui-postgres \
  --restart unless-stopped \
  -e POSTGRES_DB=agentui \
  -e POSTGRES_USER=agentui \
  -e POSTGRES_PASSWORD=dev-password \
  -p 5434:5432 \
  -v agentui-postgres:/var/lib/postgresql/data \
  -d pgvector/pgvector:pg17-trixie
```

The published port is `5434` on the host and `5432` inside the container. Create a repository-root `.env` file with the local connection and service settings:

```dotenv
POSTGRES_HOST=localhost
POSTGRES_PORT=5434
POSTGRES_DB=agentui
POSTGRES_USER=agentui
POSTGRES_PASSWORD=dev-password

OPENAI_API_KEY=replace-with-your-provider-key
# Optional; set this for an OpenAI-compatible endpoint other than the default.
OPENAI_API_URL=https://your-provider.example/v1
AGENT_CHAT_MODEL=Qwen/Qwen3.8-27B
MOJEEK_API_KEY=replace-with-your-mojeek-key
```

Use a model name and endpoint supported by your provider. `OPENAI_API_KEY` and the model service are needed for chat and embeddings; `MOJEEK_API_KEY` enables the web-search tool. Embeddings default to `qwen3-embedding-8b` with 1536 dimensions. If overriding them, set `AGENT_EMBED_MODEL` and `AGENT_EMBED_DIM` in the process environment before starting the app; the schema's vector dimension must match. The application also accepts `POSTGRES_URL` instead of the individual PostgreSQL variables. If `POSTGRES_URL` is unset, `POSTGRES_HOST` defaults to `localhost` and `POSTGRES_PORT` defaults to `5432`; database name, user, and password must still be provided.

The application opens a Psycopg connection pool at startup and closes it at shutdown; no PostgreSQL deployment change is required. The async pool defaults to a minimum of `1` and maximum of `10` connections, with a `30`-second checkout timeout. Override these values with `POSTGRES_POOL_MIN_SIZE`, `POSTGRES_POOL_MAX_SIZE`, and `POSTGRES_POOL_TIMEOUT`. These limits apply per application process, so size them against the PostgreSQL connection limit and the number of app workers. Repository operations use a connection only for the duration of a transaction. The SQL console can change session settings, so connections are reset before reuse.

Initialize a new development database from the schema file:

```sh
docker exec -i agentui-postgres psql -U agentui -d agentui < db/postgres/create_table.sql
```

**Warning:** `db/postgres/create_table.sql` drops and recreates application tables (with `CASCADE`) and seeds development data. Use it only with a fresh/disposable database or after backing up data. It enables pgvector and creates a 1536-dimensional embedding column; keep `AGENT_EMBED_DIM=1536` unless you also change the database schema and use a model that returns the matching dimension. The seed includes the `admin` account with password `ai-agent`; this is for local development only and must not be used in a shared or production environment.

### Run the application

```sh
uv run main.py
```

Open <http://localhost:8080>. The app listens on port `8080` by default; set `PORT` to use another port. Sign in with the seeded `admin` / `ai-agent` credentials after initializing the schema.

### Export chat threads

Use **Export** in the chat view to download the current conversation as a DOCX or PDF. Both formats render Markdown and task lists; PDF exports paginate long conversations and retain supported links. The thread-list context menu also lets you start a new thread or delete the selected one.

### Manage RAG evaluation cases

Open **Evaluation Cases** from the navigation menu (or visit <http://localhost:8080/evaluation-cases>) to create, edit, refresh, and delete evaluation cases. The list is scoped to the organization in the authenticated user context; the page does not provide an organization selector. Each case includes a title, description, user input, reference answer, and optional reference contexts. Title and user input are required. Deleting a case that has evaluation executions is prevented because those executions reference the case.

Select a case and choose **Run direct RAG** to retrieve up to five passages from that organization's knowledge base, generate an answer from those passages, and score the saved snapshot. These are direct-RAG results, not evaluations of `ChatAgent`, its web-search tool, or other agent behavior. Use **Execution history** to inspect prior runs, ordered evidence and source metadata, the answer, non-secret configuration, and each metric result.

The evaluator scores faithfulness and response relevancy when their answer/context and question prerequisites are available. Context precision and context recall additionally require a nonblank reference answer; optional reference contexts are retained in the execution snapshot but are not substituted for that answer. Missing inputs are shown as skipped with a reason, and provider or metric errors are shown as failed rather than as a zero score.

Evaluation generation and RAGAs judgments use the configured OpenAI-compatible provider (`OPENAI_API_KEY`, optional `OPENAI_API_URL`, `AGENT_CHAT_MODEL`, `AGENT_EMBED_MODEL`, and `AGENT_EMBED_DIM`). Questions, retrieved passages, generated answers, and reference answers may be sent to that provider; LLM judgments are probabilistic and can incur provider costs. Credentials are not stored in evaluation configuration. Runs execute in the awaited UI action—there are no batch jobs, queue, automatic retries, or automatic recovery. If the process stops mid-run, its history may show `running` until manually inspected.

Useful project commands:

```sh
uv run pytest
```

The `Makefile` also defines `test`, `check`, and `format` targets.

## Application architecture

The project separates the NiceGUI interface and its state coordination from application services and PostgreSQL persistence:

- **Application entry and access control — `main.py`:** Loads environment configuration, starts NiceGUI, mounts the document router, provides the login page, and restricts application pages to authenticated sessions. Session inactivity triggers logout.
- **Page composition and UI — `src/views/`:** `src/views/main_view.py` assembles the chat, documents, skills, evaluation cases, and admin pages. The remaining view components implement the panels, grids, dialogs, and chat/thread display.
- **UI state and actions — `src/viewmodels/`:** View models use `nicemvvm` and NiceGUI bindings to coordinate UI state, asynchronous actions, and messages between components. For example, `ChatViewModel` streams agent replies and persists the resulting conversation.
- **Data contracts and models — `src/dtos/` and `src/models/`:** DTOs carry account, conversation, skill, document, and RAG evaluation data between layers; models provide domain-facing operations.
- **Persistence — `src/repositories/postgres/`:** Psycopg clients and table-specific repositories read and write users, chat threads, skills, documents, document chunks, evaluation cases, executions, and metrics. Database connection settings are centralized in `src/repositories/postgres/client.py`.
- **Application services — `src/services/`:** `ChatAgent` builds a Haystack agent with a chat model and tools for Mojeek web search, current time, limited Python execution, skills, and knowledge-base lookup. `RagService` extracts PDF text, groups it into chunks, generates embeddings, and searches the PostgreSQL knowledge base with vector and keyword signals. Other services handle PDF/text processing, user context, and document thumbnails.
- **HTTP document endpoints — `src/routes/document_thumbnail.py`:** Exposes organization-scoped routes to download stored documents and render thumbnails. Office-document thumbnail rendering depends on a LibreOffice runtime; the project Dockerfile installs LibreOffice for its container image.
- **Database definition — `db/postgres/create_table.sql`:** Defines organizations, users, chat threads, skills, documents, chunks, evaluation cases, executions, metrics, and their indexes, including the pgvector and full-text search support used by retrieval.

A typical chat request moves from the NiceGUI view through its view model to `ChatAgent`; the agent invokes tools as needed, with repositories and services accessing PostgreSQL and external APIs. Document ingestion follows the document UI and view model into `RagService`, which stores the source document and its searchable chunks for later retrieval by chat.