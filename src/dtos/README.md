# DTO schemas

This package contains Pydantic DTOs for application and database data, plus the `SearchHit` dataclass. Unless noted otherwise, fields with a declared default can be omitted during direct construction. Fields typed with `| None` accept `None`; if they also have a default of `None`, they can be omitted too. Fields without a default are required during direct construction, although some `from_dict` methods supply fallback values.

## Shared audit models

### `ReadOnlyDTO` (`base.py`)

Read-only audit fields:

| Field | Type | Default |
| --- | --- | --- |
| `created_on` | `datetime` | `datetime.now()` evaluated when the class is defined |
| `created_by` | `str` | `""` |

`display_created_on` formats the timestamp as `YYYY-MM-DD HH:MM:SS` (fractions and timezone information are omitted). `to_dict()` returns `created_on` as an ISO string, `created_by`, and `display_created_on`. `log_change(own_id)` refreshes `created_on` and sets `created_by` to the current user only when `own_id == 0`.

### `BaseDTO` (`base.py`)

Extends `ReadOnlyDTO` with:

| Field | Type | Default |
| --- | --- | --- |
| `updated_on` | `datetime` | `datetime.now()` evaluated when the class is defined |
| `updated_by` | `str` | `""` |

It adds `display_updated_on`. Its `to_dict()` includes `updated_on` as an ISO string, `updated_by`, and `display_updated_on`, as well as the `ReadOnlyDTO` keys. `log_change(own_id)` always refreshes the update audit fields, then applies the `ReadOnlyDTO` creation behavior. Several concrete DTOs override these audit defaults with timezone-aware, per-instance timestamp factories; their conversion methods may also serialize audit fields differently.

## DTOs

### `AgentContextDTO` (`agent_context.py`)

Extends `BaseDTO`.

| Field | Type | Default |
| --- | --- | --- |
| `agent_context_id` | `int` | `0` |
| `user_id` | `int` | `0` |
| `user_name` | `str` | `""` |
| `context_name` | `str` | `""` |

`from_dict()` reads these four fields with the listed fallbacks. Its `to_dict()` returns those fields and `display_updated_on` / `display_created_on`; unlike the base implementation, it does not include raw audit fields or audit user names.

### `AgentMessageDTO` (`agent_message.py`)

Extends `ReadOnlyDTO`.

| Field | Type | Default |
| --- | --- | --- |
| `agent_message_id` | `int` | `0` |
| `agent_context_id` | `int` | `0` |
| `user_id` | `int` | `0` |
| `user_name` | `str` | `""` |
| `role` | `str` | `""` |
| `content` | `str` | `""` |

`from_dict()` reads the ID from `agent_msg_id` (not `agent_message_id`) and the creation timestamp from `created_at` (not `created_on`); it defaults `created_by` to `"system"`. `to_dict()` uses `agent_message_id` and includes the `ReadOnlyDTO` audit keys.

### `ChatThreadDTO` (`chat_thread.py`)

Extends `BaseDTO` and represents a `chat_thread` row.

| Field | Type | Default |
| --- | --- | --- |
| `chat_id` | `int` | `0` |
| `user_id` | `int` | `0` |
| `title` | `str` | `""` |
| `content` | `list[dict[str, Any]] \| None` | `None` |
| `created_on` | `datetime` | Current timezone-aware local time, per instance |
| `created_by` | `str` | `"admin"` |
| `updated_on` | `datetime` | Current timezone-aware local time, per instance |
| `updated_by` | `str` | `"admin"` |

`from_dict()` reads the matching database column names and uses the same defaults when absent. `to_dict()` returns the columns, including `datetime` objects as-is; it does not add the base display timestamp keys.

### `RagDocumentChunkDTO` (`rag_doc_chunk.py`)

Extends `ReadOnlyDTO`.

| Field | Type | Default |
| --- | --- | --- |
| `rag_chunk_id` | `int` | `0` |
| `rag_doc_id` | `int` | `0` |
| `org_id` | `int` | `0` |
| `page_ini` | `int` | `0` |
| `page_end` | `int` | `0` |
| `ordinal` | `int` | `0` |
| `content` | `str` | `""` |
| `word_count` | `int` | `0` |
| `embedding` | `list[float] \| None` | `None` |

`from_dict()` passes the supplied mapping to Pydantic construction. There is no custom `to_dict()`. `merge(other)` returns a new chunk with ID `0`, joined content, summed word count, the minimum start and maximum end page, this chunk's ordinal, and no embedding; it keeps this chunk's document and organization IDs.

### `RagDocumentDTO` (`rag_document.py`)

Extends `BaseDTO` and represents a `rag_document` row.

| Field | Type | Default |
| --- | --- | --- |
| `rag_doc_id` | `int` | `0` |
| `org_id` | `int` | `0` |
| `title` | `str` | `""` |
| `description` | `str` | `""` |
| `file_name` | `str` | `""` |
| `content_type` | `str` | `""` |
| `status` | `str` | `"⏳"` |
| `content` | `bytes \| None` | `None` |
| `page_count` | `int \| None` | `None` |
| `chunk_count` | `int \| None` | `None` |
| `language` | `str` | `"EN"` |
| `created_on` | `datetime` | Current timezone-aware local time, per instance |
| `created_by` | `str` | `""` |
| `updated_on` | `datetime` | Current timezone-aware local time, per instance |
| `updated_by` | `str` | `""` |

`from_dict()` reads the matching table columns. `to_dict()` returns those columns with timestamps as `datetime` objects, and also includes `display_updated_on` and `display_created_on`. `status` is an unrestricted string in this schema.

### `RagEvaluationCaseDTO` (`rag_evaluation_case.py`)

Extends `BaseDTO` and represents a `rag_evaluation_case` row.

| Field | Type | Default |
| --- | --- | --- |
| `rag_eval_case_id` | `int` | `0` |
| `org_id` | `int` | `0` |
| `title` | `str` | `""` |
| `description` | `str \| None` | `None` |
| `user_input` | `str` | `""` |
| `reference` | `str \| None` | `None` |
| `reference_contexts` | `list[str] \| None` | `None` |
| `created_on` | `datetime` | Current timezone-aware local time, per instance |
| `created_by` | `str` | `""` |
| `updated_on` | `datetime` | Current timezone-aware local time, per instance |
| `updated_by` | `str` | `""` |

`from_dict()` reads matching table column names. `to_dict()` returns the fields with timestamps as `datetime` objects and does not add display timestamp keys.

### `RagEvaluationExecutionDTO` (`rag_evaluation_execution.py`)

Extends `BaseDTO` and represents a `rag_evaluation_execution` row.

| Field | Type | Default |
| --- | --- | --- |
| `rag_eval_execution_id` | `int` | `0` |
| `rag_eval_case_id` | `int` | `0` |
| `user_input` | `str` | `""` |
| `reference` | `str \| None` | `None` |
| `reference_contexts` | `list[str] \| None` | `None` |
| `response` | `str \| None` | `None` |
| `retrieved_contexts` | `list[str] \| None` | `None` |
| `retrieval_metadata` | `list[dict[str, Any]] \| None` | `None` |
| `configuration` | `dict[str, Any]` | New empty dictionary per instance |
| `status` | `Literal["pending", "running", "completed", "failed"]` | `"pending"` |
| `error_message` | `str \| None` | `None` |
| `started_on` | `datetime \| None` | `None` |
| `finished_on` | `datetime \| None` | `None` |
| `created_on` | `datetime` | Current timezone-aware local time, per instance |
| `created_by` | `str` | `""` |
| `updated_on` | `datetime` | Current timezone-aware local time, per instance |
| `updated_by` | `str` | `""` |

`from_dict()` reads matching table column names. `to_dict()` returns timestamps as `datetime` objects and does not add display timestamp keys. Pydantic restricts `status` to the listed values.

### `RagEvaluationMetricDTO` (`rag_evaluation_metric.py`)

Extends `ReadOnlyDTO` and represents a `rag_evaluation_metric` row.

| Field | Type | Default |
| --- | --- | --- |
| `rag_eval_metric_id` | `int` | `0` |
| `rag_eval_execution_id` | `int` | `0` |
| `metric_name` | `str` | `""` |
| `status` | `Literal["succeeded", "failed", "skipped"]` | **Required** |
| `numeric_value` | `FiniteFloat \| None` | `None` |
| `text_value` | `str \| None` | `None` |
| `details` | `dict[str, Any]` | New empty dictionary per instance |
| `error_message` | `str \| None` | `None` |
| `created_on` | `datetime` | Current timezone-aware local time, per instance |
| `created_by` | `str` | `""` |

`from_dict()` requires the `status` key and reads other matching table column names. `to_dict()` returns `created_on` as a `datetime` object (not an ISO string) and includes no display timestamp key. `status` is constrained to the listed values, and `numeric_value` must be finite when provided.

### `SkillDTO` (`skill.py`)

Extends `BaseDTO`.

| Field | Type | Default |
| --- | --- | --- |
| `skill_id` | `int` | **Required** |
| `org_id` | `int` | **Required** |
| `name` | `str` | **Required** |
| `description` | `str` | **Required** |
| `instructions` | `str` | **Required** |
| `enabled` | `bool` | **Required** |
| `version` | `int` | **Required** |

`from_dict()` supplies fallback values for the skill and audit fields but uses `model_construct()`, bypassing normal Pydantic validation. Its `to_dict()` includes all skill and raw audit fields (timestamps remain `datetime` objects), plus both display timestamp keys.

### `UserAccountDTO` (`user_account.py`)

Extends `BaseDTO`.

| Field | Type | Default |
| --- | --- | --- |
| `org_id` | `int` | **Required** |
| `user_id` | `int` | **Required** |
| `user_name` | `str` | **Required** |
| `pass_hash` | `str` | **Required** |
| `user_role` | `str` | **Required** |
| `change_pass` | `bool` | `False` |
| `created_on` | `datetime` | Current timezone-aware local time, per instance |
| `created_by` | `str` | `""` |
| `updated_on` | `datetime` | Current timezone-aware local time, per instance |
| `updated_by` | `str` | `""` |

`from_dict()` supplies empty/zero defaults for the required account fields, converts `created_on` and `updated_on` with `dict_to_datetime`, and defaults missing audit names to `"system"`. `to_dict()` includes `pass_hash`, emits both audit timestamps as ISO strings, and adds both display timestamp keys.

### `UserActivityDTO` (`user_activity.py`)

Extends `ReadOnlyDTO`.

| Field | Type | Default |
| --- | --- | --- |
| `user_activity_id` | `int` | **Required** |
| `user_id` | `int` | **Required** |
| `activity_type` | `str` | **Required** |
| `activity_data` | `str` | **Required** |

`from_dict()` supplies zero/empty fallbacks for these fields, reads the timestamp from `created_at` (not `created_on`), and defaults `created_by` to `"system"`. `to_dict()` includes the activity fields and the `ReadOnlyDTO` audit keys.

### `SearchHit` (`search_hit.py`)

A standard-library dataclass, not a Pydantic model. All fields have defaults:

| Field | Type | Default |
| --- | --- | --- |
| `chunk_id` | `int` | `0` |
| `document_id` | `int` | `0` |
| `file_name` | `str` | `""` |
| `title` | `str` | `""` |
| `page_ini` | `int` | `0` |
| `page_end` | `int` | `0` |
| `ordinal` | `int` | `0` |
| `content` | `str` | `""` |
| `word_count` | `int` | `0` |
| `score` | `float` | `0.0` |
| `search_type` | `str` | `"hybrid"` (`"vector"`, `"keyword"`, or `"hybrid"` are the documented modes) |
| `metadata` | `dict[str, Any]` | New empty dictionary per instance |

`SearchHit` has no custom conversion methods or audit fields.

## Conversion notes

The DTOs do not share one universal serialization format: some `to_dict()` methods emit ISO timestamp strings, some emit `datetime` objects, some add display timestamp keys, and `AgentContextDTO` only emits display audit timestamps. `RagDocumentChunkDTO` and `SearchHit` have no custom `to_dict()` method. Check the individual method descriptions above when using a DTO as a database mapping or API payload.
