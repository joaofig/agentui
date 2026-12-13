# ViewModel test template

File: `tests/test_{entity}_viewmodels.py`. Tests use `unittest`
(`IsolatedAsyncioTestCase`) with `unittest.mock`, run through pytest, and never
touch a real database. Write one class per ViewModel. Full reference:
`tests/test_rag_evaluation_case_viewmodels.py`.

## Mocking rules

- Patch names **where they are looked up**:
  `src.viewmodels.{entity}.{EntityRepository}`,
  `src.viewmodels.{entity}.datetime`, `src.viewmodels.{entity}.get_user_name`,
  `src.viewmodels.{entity}_list.GridList`, and
  `src.viewmodels.{entity}_list.{EntityRepository}`.
- Repositories are `AsyncMock()`. The grid is `MagicMock()`.
- Patch `{Entity}ListViewModel.subscribe` with `patch.object` during
  construction.

## Skeleton

```python
import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

from src.dtos.{entity} import {EntityDTO}
from src.viewmodels.{entity} import {Entity}ViewModel
from src.viewmodels.{entity}_list import {Entity}ListViewModel


class {Entity}ViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_{var}(self, {var}_id: int = 0) -> {EntityDTO}:
        """Create a representative {var} DTO for view-model tests.

        Args:
            {var}_id: ID to assign to the {var}.

        Returns:
            A populated {var} DTO.
        """
        return {EntityDTO}(
            {pk}={var}_id,
            org_id=3,
            # ...every field with a distinctive value...
            created_on=datetime(2026, 11, 21, 14, 50, tzinfo=UTC),
            created_by="creator",
            updated_on=datetime(2026, 11, 22, 14, 50, tzinfo=UTC),
            updated_by="editor",
        )


class {Entity}ListViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_view_model(self) -> tuple[{Entity}ListViewModel, MagicMock, AsyncMock]:
        """Build a list view model with mocked grid and repository.

        Returns:
            The view model, grid mock, and repository mock.
        """
        grid = MagicMock()
        repository = AsyncMock()
        with (
            patch("src.viewmodels.{entity}_list.GridList", return_value=grid),
            patch(
                "src.viewmodels.{entity}_list.{EntityRepository}",
                return_value=repository,
            ),
            patch.object({Entity}ListViewModel, "subscribe"),
        ):
            view_model = {Entity}ListViewModel()
        return view_model, grid, repository


if __name__ == "__main__":
    unittest.main()
```

## Required cases

Singular:

1. `copy` then `to_dto` round-trips every field, and lists are not shared
   (`assertIsNot`).
2. `None` and empty values survive the round trip (use `subTest`).
3. `to_dto` on a new entity stamps `created_*` and `updated_*`. Patch
   `datetime` and `get_user_name` with `side_effect`.
4. `to_dto` on an existing entity keeps `created_*` and refreshes `updated_*`.
5. `save` applies the generated ID from the repository result.
6. `save` keeps the current ID when the result has no ID.
7. `save` propagates repository errors.
8. `load` calls the repository with `{pk}` and `org_id` and copies the result.
9. `load` with a miss (`None`) leaves the state unchanged.
10. `load` with `{pk} <= 0` never instantiates the repository.
11. `_on_call` dispatches `copy`, `save`, and `load` (patch `save`/`load` with
    `AsyncMock`).

Plural:

1. `__init__` wires the grid, repository, defaults, and
   `subscribe(channel="{entity}_list", message="load", handler=vm._on_load)`.
2. `load` calls `repository.list(org_id=...)` and `grid.replace([dto.to_dict() ...])`.
3. `load` for a different org clears the selection.
4. A failed `load` propagates and leaves the grid, org, and selection intact.
5. The `"load"` message and `_on_load` both reload.
6. `{var}_selected` sets the ID, `delete_enabled`, and org. An ID of `"0"`
   disables delete.
7. `{var}_selected` without `{pk}` changes nothing.
8. `delete` uses the selection, then reloads. Assert the order with
   `repository.method_calls`.
9. `delete` with no match does not reload or clear the selection.
10. A failing `delete` propagates and preserves the selection.
11. `delete` with an invalid ID or org is ignored (`subTest` table).
