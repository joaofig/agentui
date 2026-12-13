---
name: generate-viewmodel
description: Generate NiceGUI/nicemvvm ViewModels for this project, either a singular (single-entity editor) ViewModel or a plural (list/grid) ViewModel, plus matching unit tests. Use when asked to create, scaffold, or add a ViewModel, list ViewModel, or "view model" for an entity backed by a DTO and a Postgres repository.
---

# Generate ViewModels

This project uses MVVM on top of NiceGUI with `nicemvvm`. Every persisted
entity has up to two ViewModels:

| Kind | Purpose | File | Class |
|------|---------|------|-------|
| Singular | Edit one entity (dialog form) | `src/viewmodels/<entity>.py` | `<Entity>ViewModel` |
| Plural | List entities in a grid, select, delete | `src/viewmodels/<entity>_list.py` | `<Entity>ListViewModel` |

The canonical reference pair is `src/viewmodels/rag_evaluation_case.py` and
`src/viewmodels/rag_evaluation_case_list.py`, tested by
`tests/test_rag_evaluation_case_viewmodels.py`. When in doubt, mirror them.
Older files (`user_account*.py`, `skill.py`) deviate in small ways; do not copy
those deviations (see "Pitfalls").

## Inputs to gather first

Before generating, read these and derive the placeholders below. Ask the user
only for what cannot be derived.

1. The DTO: `src/dtos/<entity>.py` (fields, nullable types, `to_dict`).
2. The repository: `src/repositories/postgres/<entity>.py` (exact signatures of
   `list`, `load`, `save`, `delete`, and their keyword names).
3. Which kind(s) to produce: singular, plural, or both (default: both).

| Placeholder | Meaning | Example |
|-------------|---------|---------|
| `{Entity}` | PascalCase entity name | `RagEvaluationCase` |
| `{entity}` | snake_case module name | `rag_evaluation_case` |
| `{EntityDTO}` | DTO class | `RagEvaluationCaseDTO` |
| `{EntityRepository}` | Repository class | `RagEvaluationCaseRepository` |
| `{pk}` | Primary-key field / kwarg | `rag_eval_case_id` |
| `{var}` / `{Var}` | Short local name for one entity | `case` / `Case` |
| `{human readable entity}` | Name used in docstrings | `RAG evaluation case` |
| `{items}` | Plural attribute holding the `GridList` | `cases` |
| `{channel}` | Broadcast channel, `"{entity}_list"` | `"rag_evaluation_case_list"` |
| `{selected_msg}` | Selection message, `"{var}_selected"` | `"case_selected"` |

If the repository lacks a method the template needs (for example `delete`
returning `bool`, or an org-scoped `load`), stop and tell the user rather than
inventing repository code.

## Workflow

1. Gather inputs (above). Confirm the DTO field list and the repository
   signatures.
2. Generate the singular ViewModel from `references/singular.md`.
3. Generate the plural ViewModel from `references/plural.md`.
4. Generate tests from `references/tests.md` into
   `tests/test_{entity}_viewmodels.py` (write them first if following TDD).
5. Run the quality gates and fix anything they report:
   ```sh
   uv run ruff format
   uv run ruff check
   uv run pytest tests/test_{entity}_viewmodels.py
   ```
6. Report the files you created and how a view should use them (see "Wiring").

## Conventions (must follow)

- Decorate both classes with `@binding.bindable_dataclass` and subclass
  `nicemvvm.viewmodels.view_model.ViewModel`.
- **Singular**: declare bindable fields as dataclass fields mirroring the DTO.
  Call `super().__init__()` in `__post_init__`. Use
  `field(default_factory=lambda: datetime.now().astimezone())` for timestamps.
- **Plural**: define an explicit `__init__` that calls `super().__init__()`,
  sets `selected_id = 0`, `delete_enabled = False`, `org_id = 1`, the
  `GridList`, the repository instance, then calls `self.subscribe(...)` for the
  `{channel}`/`"load"` broadcast.
- Views talk to ViewModels only through `await vm.call(msg, **kwargs)`, which
  is handled by `async def _on_call(self, msg: str, **kwargs: Any) -> Any`
  using a `match` statement that ends with `return None`.
  - Singular messages: `"copy"`, `"load"`, `"save"`.
  - Plural messages: `"load"`, `{selected_msg}`, `"delete"`.
- Coerce kwargs at the boundary with `int(...)`: they arrive from grid rows as
  strings or ints.
- Scope every repository read and delete by `org_id`.
- Audit fields: `to_dto()` keeps `created_on`/`created_by` for existing rows
  (`{pk} > 0`) and stamps new ones with `datetime.now().astimezone()` and
  `get_user_name()`. It always refreshes `updated_on`/`updated_by`.
- Copy mutable values such as lists in both `copy()` and `to_dto()` so the
  ViewModel and the DTO never share them. Preserve `None` versus empty.
- Let repository errors propagate. Views catch them and call `ui.notify`. Do
  not swallow exceptions in the ViewModel.
- Type-hint everything and write Google-style docstrings on every method,
  including private ones.
- Keep files short (about 150 lines or fewer). Add extra messages, for example
  `"exists"` in `rag_document.py`, only when the user asks for them.

## Wiring (tell the user; generate only if asked)

- The list ViewModel is created in `src/views/main_view.py` and loaded with
  `ManagedTasks().create(list_vm.call("load"))`.
- The grid view sends `{selected_msg}` on row selection and `"delete"` after
  confirmation, then opens a dialog bound to a fresh singular ViewModel after
  `await vm.call("load", {pk}=..., org_id=...)`.
- After a dialog returns `"save"`, the view reloads the list with
  `await list_vm.call("load", org_id=org_id)`. A ViewModel can trigger the
  same reload with `await self.broadcast("{channel}", "load")`.

## Pitfalls seen in older ViewModels (do not reproduce)

- Class-level `datetime.now()` defaults (`user_account.py`, `skill.py`,
  `rag_document.py`), which are evaluated once at import. Use
  `default_factory`.
- Clearing the selection and reloading even when `delete` matched nothing.
  Reload and clear only if the repository reports success.
- Not clearing the selection when `org_id` changes.
- Missing type hints and docstrings (`user_account_list.py`).
- Loading with an unscoped ID (no `org_id`).
