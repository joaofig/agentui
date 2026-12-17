from typing import Any

from src.dtos.skill_file import SkillFileDTO
from src.repositories.postgres.skill_file import SkillFileRepository


class SkillFileModel:
    """Model operations for skill files."""

    repo: SkillFileRepository = SkillFileRepository()

    async def list(self, skill_id: int, org_id: int) -> list[SkillFileDTO]:
        """List files attached to an organization-owned skill.

        Args:
            skill_id: Parent skill whose files should be returned.
            org_id: Organization that must own the parent skill.

        Returns:
            The skill's files.
        """
        return await self.repo.list(skill_id, org_id)

    async def load(
        self, skill_file_id: int, skill_id: int, org_id: int
    ) -> SkillFileDTO | None:
        """Load a file through its parent and organization scope.

        Args:
            skill_file_id: ID of the file to load.
            skill_id: Parent skill that must own the file.
            org_id: Organization that must own the parent skill.

        Returns:
            The matching file, or None when it does not exist in scope.
        """
        return await self.repo.load(skill_file_id, skill_id, org_id)

    async def save(self, skill_file: SkillFileDTO) -> dict[str, Any]:
        """Persist a skill file.

        Args:
            skill_file: File data and parent scope to save.

        Returns:
            The saved file mapping, including its generated ID when inserted.
        """
        return await self.repo.save(skill_file)

    async def delete(self, skill_file_id: int, skill_id: int, org_id: int) -> bool:
        """Delete a file attached to an organization-owned skill.

        Args:
            skill_file_id: ID of the file to delete.
            skill_id: Parent skill that must own the file.
            org_id: Organization that must own the parent skill.

        Returns:
            True when a file was deleted, otherwise False.
        """
        return await self.repo.delete(skill_file_id, skill_id, org_id)
