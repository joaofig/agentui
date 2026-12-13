from src.dtos.skill import SkillDTO
from src.repositories.postgres.skill import SkillRepository


class SkillModel:
    repo: SkillRepository = SkillRepository()

    async def list(self, org_id: int = 1) -> list[SkillDTO]:
        """List skills belonging to an organization.

        Args:
            org_id: ID of the organization whose skills should be returned.

        Returns:
            The organization's skills.
        """
        return await self.repo.list(org_id)

    async def load(self, org_id: int = 1, name: str = "") -> SkillDTO | None:
        """Load a skill by name within an organization.

        Args:
            org_id: Organization that must own the skill.
            name: Name of the skill to load.

        Returns:
            The matching skill, or None when it does not exist.
        """
        return await self.repo.load(org_id, name)

    async def save(self, skill: SkillDTO) -> dict[str, object]:
        """Persist a skill.

        Args:
            skill: Skill data to save.

        Returns:
            The saved skill mapping, including its generated ID when inserted.
        """
        return await self.repo.save(skill)

    async def delete(self, skill_id: int, org_id: int) -> None:
        """Delete a skill owned by an organization.

        Args:
            skill_id: ID of the skill to delete.
            org_id: Organization that must own the skill.
        """
        await self.repo.delete(skill_id, org_id)
