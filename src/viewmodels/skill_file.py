from dataclasses import field
from datetime import datetime
from typing import Any

from nicegui import binding
from nicemvvm.tools.user import get_user_name
from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.skill_file import SkillFileDTO
from src.models.skill_file import SkillFileModel

SkillFileRepository = SkillFileModel


@binding.bindable_dataclass
class SkillFileViewModel(ViewModel):
    """View model for editing an individual skill file."""

    skill_file_id: int = 0
    skill_id: int = 0
    org_id: int = 1
    path: str = ""
    content: bytes = b""
    mime: str = ""
    created_on: datetime = field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    def __post_init__(self) -> None:
        """Initialize base view-model behavior after dataclass construction."""
        super().__init__()

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle copy, load, and save actions from the skill-file view.

        Args:
            msg: Action message to handle.
            **kwargs: Action data such as a file DTO, file ID, or parent scope.

        Returns:
            None.
        """
        match msg:
            case "copy":
                skill_file = kwargs.get("skill_file")
                if isinstance(skill_file, SkillFileDTO):
                    self.copy(skill_file)

            case "load":
                skill_file_id = kwargs.get("skill_file_id", self.skill_file_id)
                skill_id = kwargs.get("skill_id", self.skill_id)
                org_id = kwargs.get("org_id", self.org_id)
                await self.load(
                    skill_file_id=int(skill_file_id),
                    skill_id=int(skill_id),
                    org_id=int(org_id),
                )

            case "save":
                await self.save()
        return None

    def copy(self, skill_file: SkillFileDTO) -> None:
        """Copy file, parent, and audit fields from a DTO.

        Args:
            skill_file: Source skill-file DTO.
        """
        self.skill_file_id = skill_file.skill_file_id
        self.skill_id = skill_file.skill_id
        self.org_id = skill_file.org_id
        self.path = skill_file.path
        self.content = skill_file.content
        self.mime = skill_file.mime
        self.created_on = skill_file.created_on
        self.created_by = skill_file.created_by
        self.updated_on = skill_file.updated_on
        self.updated_by = skill_file.updated_by

    def to_dto(self) -> SkillFileDTO:
        """Build a DTO using current fields and refreshed audit metadata.

        Returns:
            A skill-file DTO populated from this view model.
        """
        is_existing = self.skill_file_id > 0
        return SkillFileDTO(
            skill_file_id=self.skill_file_id,
            skill_id=self.skill_id,
            org_id=self.org_id,
            path=self.path,
            content=self.content,
            mime=self.mime,
            created_on=(
                self.created_on if is_existing else datetime.now().astimezone()
            ),
            created_by=self.created_by if is_existing else get_user_name(),
            updated_on=datetime.now().astimezone(),
            updated_by=get_user_name(),
        )

    async def load(
        self,
        skill_file_id: int | None = None,
        skill_id: int | None = None,
        org_id: int | None = None,
    ) -> None:
        """Load a file under a parent skill, or prepare a new file for that skill.

        Args:
            skill_file_id: File ID; defaults to the current file ID.
            skill_id: Parent skill ID; defaults to the current parent.
            org_id: Organization owning the parent; defaults to the current org.
        """
        file_id = self.skill_file_id if skill_file_id is None else skill_file_id
        parent_id = self.skill_id if skill_id is None else skill_id
        organization_id = self.org_id if org_id is None else org_id
        if parent_id <= 0 or organization_id <= 0:
            return
        if file_id <= 0:
            self.skill_file_id = 0
            self.skill_id = parent_id
            self.org_id = organization_id
            return

        repository = SkillFileRepository()
        skill_file = await repository.load(
            skill_file_id=file_id, skill_id=parent_id, org_id=organization_id
        )
        if skill_file is not None:
            self.copy(skill_file)

    async def save(self) -> None:
        """Persist this file and apply its generated ID when inserted."""
        skill_file = self.to_dto()
        repository = SkillFileRepository()
        result = await repository.save(skill_file)
        skill_file_id = result.get("skill_file_id")
        if isinstance(skill_file_id, int) and skill_file_id > 0:
            skill_file.skill_file_id = skill_file_id
        self.copy(skill_file)
