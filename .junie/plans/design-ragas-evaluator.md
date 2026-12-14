---
sessionId: session-261214-174833-103g
---

# Requirements

### Goal
Add a RAGAs evaluator to the existing evaluation-case panel. A user selects one case, runs a **direct RAG** retrieval-and-answer flow, and inspects its execution history, evidence, and individual metric outcomes.

### Behavior
- Evaluate the selected organization's case against its own knowledge base. Clearly label results as direct-RAG results, not evaluations of `ChatAgent` or its web-search/tool behavior.
- Record the case inputs, ordered retrieved passages and source metadata, generated answer, non-secret configuration, timestamps, status, and metric results.
- Score faithfulness, response relevancy, context precision, and context recall when their required inputs are available. Explain skipped and failed metrics; never substitute zero for an unavailable score.
- Offer a run action and selectable execution history in the existing case panel. Disable duplicate runs in the current panel while busy and show progress, errors, and results.
- Use the approved `ragas` dependency. Do not add any other direct dependency without asking.

### Exclusions
No batch runs, job queue, automatic retries, change to existing endpoint contracts, or evaluation of the full chat agent.

# Technical Design

### Existing architecture
`RagEvaluationCaseListViewModel` and `RagEvaluationCasePanel` manage organization-scoped case selection. `RagService.search` returns ordered `SearchHit` objects using hybrid retrieval; its synchronous embedding call currently blocks despite the async method. `RagEvaluationExecutionRepository` and `RagEvaluationMetricRepository` already persist snapshots and scoped metric rows, with ownership checked through the case. Existing DTOs and tables support this design without a migration.

### Pipeline and contracts
- Add an async orchestrator `run(case_id: int, org_id: int) -> RagEvaluationExecutionDTO`. Load the case through `RagEvaluationCaseModel` before creating a snapshot. Reuse scoped repositories for every execution and metric operation; reject missing or foreign cases. Match the application's existing organization context rather than treating client-supplied IDs as authorization.
- A direct-RAG adapter accepts the case question and organization, awaits `RagService.search` with the existing default limit of 5, and passes the exact ordered passage text to an async OpenAI-compatible generator. Instruct it to answer only from the provided passages. Return the answer, ordered contexts, and position-aligned `SearchHit` source IDs, title/file, pages, search type and score. For zero hits, return a deterministic insufficient-evidence answer and empty contexts rather than inventing evidence.
- A RAGAs adapter consumes the snapshot and returns one `RagEvaluationMetricDTO` per configured metric. Use the compatible collections-based asynchronous RAGAs API; configure its LLM and embeddings with the existing OpenAI-compatible `OPENAI_API_KEY` / `OPENAI_API_URL`, `AGENT_CHAT_MODEL` and embedding settings. Reuse the default chat model from `ChatAgent` when unset. Persist model identifiers, retrieval limit, metric names, prompt/version identifier and RAGAs version, never credentials. Validate provider and embedding support rather than silently switching providers.
- Faithfulness requires response and nonempty retrieved contexts; response relevancy requires question, response, LLM and embeddings; context precision and recall require question, nonempty retrieved contexts and a nonblank reference answer. Missing prerequisites produce `skipped` rows with a reason; retain `reference_contexts` in the snapshot but do not claim these metrics score it. Treat exceptions and non-finite numeric results as `failed` metric rows, not scores.
- Persist an execution as `pending`, then `running` with start time; save retrieval and response snapshots before scoring, and save each metric independently. Mark `completed` when all applicable metrics succeed, including cases with skips; mark `failed` with a sanitized explanation if retrieval, generation, persistence or any applicable metric fails. Preserve already-written outcomes and finish timestamps whenever storage remains available. No database state can be guaranteed if the database itself is unavailable.
- Run in the awaited UI action rather than an unmanaged background job. Handle cancellation by attempting to mark the run failed, but acknowledge that a process crash can leave `running` records; show their status without claiming automatic recovery.
- Move only `embed_query` inside `RagService.search` to `asyncio.to_thread`, preserving keyword fallback and the method signature. Do not call `search_and_format`, which invokes `asyncio.run` and loses structured hits.

```mermaid
graph LR
    Panel --> ViewModel
    ViewModel --> Orchestrator
    Orchestrator --> DirectRAG
    DirectRAG --> RagService
    DirectRAG --> Generator
    Orchestrator --> RAGAsAdapter
    RAGAsAdapter --> Provider
    Orchestrator --> ScopedRepositories
    ViewModel --> ScopedRepositories
```

### File structure
- Add `src/services/rag_evaluation.py` for orchestration, `src/services/rag_evaluation_rag.py` for retrieval/generation, and `src/services/rag_evaluation_metrics.py` for RAGAs integration.
- Modify `src/services/rag_service.py` for nonblocking query embedding; extend `src/viewmodels/rag_evaluation_case_list.py` and `src/views/rag_evaluation_case_panel.py` for run/history state and controls, extracting a results view only if needed.
- Update `pyproject.toml` and `uv.lock` with `uv add ragas` after verifying dependency resolution on pinned Python 3.14; update relevant tests and `README.md` with configuration, provider data sharing, and limitations.

### Risks
RAGAs and its transitive dependencies must resolve against this project's pinned Python and existing dependencies; stop and report incompatibility rather than silently change Python or add another direct dependency. LLM judgments are probabilistic, incur provider cost, and send questions, passages and references to the configured provider. Scoped repositories enforce case ownership but do not by themselves establish authentication.

# Testing

### Validation
- Use mocked async generators, RAGAs metrics and repositories for deterministic tests; verify snapshot contents, ordered metadata, actual scoring inputs, scoped reads/writes, and isolation between cases and organizations.
- Cover missing references, null versus empty reference contexts, no hits, failed retrieval/generation, individual metric exceptions, non-finite scores, partial persistence, cancellation and repeated executions.
- Extend `tests/test_rag_service.py`, `tests/test_rag_evaluation_case_viewmodels.py`, and `tests/test_rag_evaluation_case_views.py`; add focused adapter/orchestrator tests using existing `unittest` and `AsyncMock` conventions. Test run-button busy behavior, history selection, and visible skipped/failed reasons.
- Run existing and new tests using `uv run pytest`; run `uv run ruff format --check` and `uv run ruff check`. Verify public type hints and Google-style docstrings. A live provider smoke test is optional and must not be required for automated tests.

# Delivery Steps

### ✓ Step 1: Create direct retrieval and answer adapter
The evaluator can produce an evidence-aligned direct-RAG answer for an organization-owned case.

- Add the direct-RAG adapter and use `RagService.search` with ordered `SearchHit` snapshots and the existing OpenAI-compatible generator configuration.
- Move synchronous query embedding off the event loop while preserving existing search fallback behavior.
- Add tests for source ordering, empty retrieval, organization scoping, and search regressions.

### ✓ Step 2: Implement RAGAs metric scoring
A snapshot can be scored independently with explicit metric successes, skips, and failures.

- Add the approved `ragas` dependency using `uv` after checking Python and dependency compatibility.
- Implement the asynchronous RAGAs adapter for faithfulness, response relevancy, context precision, and context recall using existing provider settings.
- Test prerequisite checks, provider errors, non-finite values, and metric input mapping with mocked providers.

### ✓ Step 3: Orchestrate and persist evaluation runs
Each evaluation run saves its snapshot and individual outcomes under the owning case.

- Add the async orchestration service using the existing case model and organization-scoped execution and metric repositories.
- Implement the documented lifecycle, partial-result preservation, error handling, and cancellation behavior.
- Test successful and failed runs, ownership checks, repeated executions, and persistence failures.

### ✓ Step 4: Expose run and history in the case panel
Users can run a selected case and inspect its execution history and metric outcomes.

- Extend the existing case-list view model and panel with busy state, run action, scoped history, and result details.
- Show evidence, answer, configuration, skipped reasons, and errors without presenting direct-RAG results as chat-agent evaluations.
- Extend view-model and view tests; document configuration and limitations, then run tests and both Ruff gates.