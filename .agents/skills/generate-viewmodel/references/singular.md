# Singular ViewModel template

File: `src/viewmodels/{entity}.py`. Replace placeholders and the
`# --- fields ---` region with one line per DTO field, using the DTO's types
and these defaults: `int` → `0` (`org_id` → `1`), `str` → `""`,
`bool` → `False`, `X | None` → `None`, `datetime` → `field(default_factory=...)`.
Omit `from dataclasses import field` only if no field needs a factory.

```python
from dataclasses import field
from datetime import datetime
from typing import Any

from nicegui import binding
from nicemvvm.tools.user import get_user_name
from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.{entity} import {EntityDTO}
from src.repositories.postgres.{entity} import {EntityRepository}


@binding.bindable_dataclass
class {Entity}ViewModel(ViewModel):
    """View model for editing an individual {human readable entity}."""

    {pk}: int = 0
    org_id: int = 1
    # --- fields: one per DTO domain field ---
    created_on: datetime = field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    def __post_init__(self) -> None:
        """Initialize base view-model behavior after dataclass construction."""
        super().__init__()

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle copy, load, and save actions from the {var} view.

        Args:
            msg: Action message to handle.
            **kwargs: Action data such as a {var} DTO, {var} ID, or organization ID.

        Returns:
            None.
        """
        match msg:
            case "copy":
                {var} = kwargs.get("{var}")
                if isinstance({var}, {EntityDTO}):
                    self.copy({var})

            case "load":
                {var}_id = kwargs.get("{pk}", self.{pk})
                org_id = kwargs.get("org_id", self.org_id)
                await self.load({pk}=int({var}_id), org_id=int(org_id))

            case "save":
                await self.save()
        return None

    def copy(self, {var}: {EntityDTO}) -> None:
        """Copy all {var} fields from a DTO into this view model.

        Args:
            {var}: Source {var} DTO.
        """
        self.{pk} = {var}.{pk}
        self.org_id = {var}.org_id
        # self.<field> = {var}.<field>  (one line per field)
        # Lists: self.<f> = None if {var}.<f> is None else list({var}.<f>)
        self.created_on = {var}.created_on
        self.created_by = {var}.created_by
        self.updated_on = {var}.updated_on
        self.updated_by = {var}.updated_by

    def to_dto(self) -> {EntityDTO}:
        """Build a {var} DTO using the current fields and audit metadata.

        Returns:
            A {var} DTO populated from this view model.
        """
        is_existing = self.{pk} > 0
        return {EntityDTO}(
            {pk}=self.{pk},
            org_id=self.org_id,
            # <field>=self.<field>,  (copy lists as in copy())
            created_on=(
                self.created_on if is_existing else datetime.now().astimezone()
            ),
            created_by=self.created_by if is_existing else get_user_name(),
            updated_on=datetime.now().astimezone(),
            updated_by=get_user_name(),
        )

    async def load(self, {pk}: int | None = None, org_id: int | None = None) -> None:
        """Load a {var} by ID and organization without replacing state on a miss.

        Args:
            {pk}: {Var} ID; defaults to this view model's current ID.
            org_id: Owning organization; defaults to this view model's organization.
        """
        {var}_id = self.{pk} if {pk} is None else {pk}
        organization_id = self.org_id if org_id is None else org_id
        if {var}_id <= 0:
            return

        repository = {EntityRepository}()
        {var} = await repository.load({pk}={var}_id, org_id=organization_id)
        if {var} is not None:
            self.copy({var})

    async def save(self) -> None:
        """Persist this {var} and apply its generated ID when inserted."""
        {var} = self.to_dto()
        repository = {EntityRepository}()
        result = await repository.save({var})
        {var}_id = result.get("{pk}")
        if isinstance({var}_id, int) and {var}_id > 0:
            {var}.{pk} = {var}_id
        self.copy({var})
```

## Variations

- **Repository loads by a natural key** (for example `SkillRepository.load(org_id, name)`):
  change `load`'s parameters to match, and skip the query when the key is
  empty.
- **Form-only fields** that are not persisted (for example `password_1` and
  `password_2` in `user_account.py`): declare them after the audit fields and
  leave them out of `copy`/`to_dto`.
- **Post-save side effects** (for example indexing in `rag_document.py`): put
  them in the `"save"` case and run long work with
  `background_tasks.create(...)`, then `await self.broadcast("{entity}_list", "load")`.
- **Repository `save` returning something other than a dict**: adapt the
  generated-ID handling to the real return type. Do not change the repository.
