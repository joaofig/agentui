from typing import Any

from nicegui import binding
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.models.skill_file import SkillFileModel

SkillFileRepository = SkillFileModel


@binding.bindable_dataclass
class SkillFileListViewModel(ViewModel):
    """View model for listing files belonging to a selected parent skill."""

    def __init__(self) -> None:
        """Initialize the file list and its selected-parent scope."""
        super().__init__()
        self.selected_id: int = 0
        self.delete_enabled: bool = False
        self.skill_id: int = 0
        self.org_id: int = 1
        self.skill_files: GridList = GridList()
        self.repository: SkillFileRepository = SkillFileRepository()
        self.subscribe(
            channel="skill_file_list",
            message="load",
            handler=self._on_load,
        )
        self.subscribe(
            channel="skill_file_list",
            message="skill_selected",
            handler=self._on_skill_selected,
        )

    async def load(
        self, skill_id: int | None = None, org_id: int | None = None
    ) -> None:
        """Load files for the selected skill and replace the observable grid.

        Args:
            skill_id: Parent skill; defaults to the current selection.
            org_id: Organization owning the parent; defaults to the current org.
        """
        parent_id = self.skill_id if skill_id is None else skill_id
        organization_id = self.org_id if org_id is None else org_id
        if parent_id <= 0 or organization_id <= 0:
            self.skill_files.replace([])
            if parent_id != self.skill_id or organization_id != self.org_id:
                self._clear_selection()
            self.skill_id = parent_id
            self.org_id = organization_id
            return

        skill_files = await self.repository.list(
            skill_id=parent_id, org_id=organization_id
        )
        self.skill_files.replace([skill_file.to_dict() for skill_file in skill_files])
        if parent_id != self.skill_id or organization_id != self.org_id:
            self._clear_selection()
        self.skill_id = parent_id
        self.org_id = organization_id

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle file-list loading, selection, and scoped deletion.

        Args:
            msg: Action message to handle.
            **kwargs: Optional file ID, parent skill ID, and organization ID.

        Returns:
            None.
        """
        match msg:
            case "load":
                skill_id = int(kwargs.get("skill_id", self.skill_id))
                org_id = int(kwargs.get("org_id", self.org_id))
                await self.load(skill_id=skill_id, org_id=org_id)

            case "skill_file_selected":
                if "skill_file_id" in kwargs:
                    skill_id = int(kwargs.get("skill_id", self.skill_id))
                    org_id = int(kwargs.get("org_id", self.org_id))
                    if skill_id == self.skill_id and org_id == self.org_id:
                        self.selected_id = int(str(kwargs["skill_file_id"]))
                        self.delete_enabled = self.selected_id > 0

            case "delete":
                skill_file_id = int(kwargs.get("skill_file_id", self.selected_id) or 0)
                skill_id = int(kwargs.get("skill_id", self.skill_id) or 0)
                org_id = int(kwargs.get("org_id", self.org_id) or 0)
                if (
                    skill_file_id > 0
                    and skill_id == self.skill_id
                    and org_id == self.org_id
                    and skill_id > 0
                    and org_id > 0
                ):
                    deleted = await self.repository.delete(
                        skill_file_id=skill_file_id, skill_id=skill_id, org_id=org_id
                    )
                    if deleted:
                        self._clear_selection()
                        await self.load(skill_id=skill_id, org_id=org_id)
        return None

    async def _on_load(self, **kwargs: Any) -> None:
        """Reload files after a list notification.

        Args:
            **kwargs: Optional skill ID and organization ID for the list scope.
        """
        skill_id = int(kwargs.get("skill_id", self.skill_id))
        org_id = int(kwargs.get("org_id", self.org_id))
        await self.load(skill_id=skill_id, org_id=org_id)

    async def _on_skill_selected(self, **kwargs: Any) -> None:
        """Reload files after a skill selection notification.

        Args:
            **kwargs: Optional skill ID and organization ID for the list scope.
        """
        skill_id = int(kwargs.get("skill_id", self.skill_id))
        org_id = int(kwargs.get("org_id", self.org_id))
        await self.load(skill_id=skill_id, org_id=org_id)

    def _clear_selection(self) -> None:
        """Reset the selected file and its delete-enabled state."""
        self.selected_id = 0
        self.delete_enabled = False
