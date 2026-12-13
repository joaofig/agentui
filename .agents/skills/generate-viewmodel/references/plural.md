# Plural (list) ViewModel template

File: `src/viewmodels/{entity}_list.py`. The repository instance and the
`GridList` are built in `__init__` so tests can patch them at module level.

The `delete` branch assumes `repository.delete(...)` returns `bool`. If it
returns `None` (for example `SkillRepository.delete`), ask whether to change
the repository. Otherwise, clear the selection and reload unconditionally, and
say in your report that you did.

```python
from typing import Any

from nicegui import binding
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.repositories.postgres.{entity} import {EntityRepository}


@binding.bindable_dataclass
class {Entity}ListViewModel(ViewModel):
    """View model for listing {items} belonging to an organization."""

    def __init__(self) -> None:
        """Initialize the {var} list and subscribe to reload notifications."""
        super().__init__()
        self.selected_id: int = 0
        self.delete_enabled: bool = False
        self.org_id: int = 1
        self.{items}: GridList = GridList()
        self.repository: {EntityRepository} = {EntityRepository}()
        self.subscribe(
            channel="{entity}_list",
            message="load",
            handler=self._on_load,
        )

    async def load(self, org_id: int | None = None) -> None:
        """Load {items} for an organization and replace the observable grid.

        Args:
            org_id: Organization to load; defaults to the current organization.
        """
        organization_id = self.org_id if org_id is None else org_id
        {items} = await self.repository.list(org_id=organization_id)
        self.{items}.replace([{var}.to_dict() for {var} in {items}])
        if organization_id != self.org_id:
            self._clear_selection()
        self.org_id = organization_id

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle {var}-list load, selection, and delete actions.

        Args:
            msg: Action message to handle.
            **kwargs: Optional {var} ID and organization ID.

        Returns:
            None.
        """
        match msg:
            case "load":
                org_id = int(kwargs.get("org_id", self.org_id))
                await self.load(org_id=org_id)

            case "{var}_selected":
                if "{pk}" in kwargs:
                    organization_id = int(kwargs.get("org_id", self.org_id))
                    if organization_id != self.org_id:
                        self._clear_selection()
                    self.selected_id = int(str(kwargs["{pk}"]))
                    self.delete_enabled = self.selected_id > 0
                    self.org_id = organization_id

            case "delete":
                {var}_id = int(kwargs.get("{pk}", self.selected_id) or 0)
                organization_id = int(kwargs.get("org_id", self.org_id) or 0)
                if {var}_id > 0 and organization_id > 0:
                    deleted = await self.repository.delete(
                        {pk}={var}_id, org_id=organization_id
                    )
                    if deleted:
                        self._clear_selection()
                        await self.load(org_id=organization_id)
        return None

    async def _on_load(self, **kwargs: Any) -> None:
        """Reload {items} after a list notification.

        Args:
            **kwargs: Optional organization ID used to filter the {var} list.
        """
        organization_id = int(kwargs.get("org_id", self.org_id))
        await self.load(org_id=organization_id)

    def _clear_selection(self) -> None:
        """Reset the selected {var} and its delete-enabled state."""
        self.selected_id = 0
        self.delete_enabled = False
```

## Notes

- `{items}` must be the attribute name the grid view binds to (for example
  `cases`, `skills`, `documents`). Keep it consistent with an existing view if
  one exists.
- Rows in the grid come from `DTO.to_dict()`, so the DTO must include `{pk}`
  and `org_id` in `to_dict()`. The grid sends them back with `{var}_selected`.
- For a non-org-scoped entity (for example `user_account_list.py`), remove
  `org_id` from `load`, selection, and delete only if the repository has no
  `org_id` parameter.
