from typing import Any, LiteralString, cast

from src.dtos.skill_file import SkillFileDTO
from src.repositories.postgres.base import PostgresRepositoryAsync


class SkillFileRepository(PostgresRepositoryAsync):
    """PostgreSQL repository for files attached to organization-owned skills."""

    async def list(self, skill_id: int, org_id: int) -> list[SkillFileDTO]:
        """List files for a skill owned by the requested organization.

        Args:
            skill_id: Parent skill whose files should be listed.
            org_id: Organization that must own the parent skill.

        Returns:
            The matching skill-file DTOs, or an empty list for invalid scope.
        """
        if skill_id <= 0 or org_id <= 0:
            return []

        sql: LiteralString = """
            SELECT  skill_file.skill_file_id, skill_file.skill_id, skill.org_id,
                    skill_file.path, skill_file.content, skill_file.mime,
                    skill_file.created_on, skill_file.created_by,
                    skill_file.updated_on, skill_file.updated_by
            FROM    skill_file
            JOIN    skill ON skill.skill_id = skill_file.skill_id
            WHERE   skill_file.skill_id = %s
                AND skill.org_id = %s
            ORDER BY skill_file.path, skill_file.skill_file_id
        """
        result = await self.execute_query(sql, (skill_id, org_id))
        return [SkillFileDTO.from_dict(cast(dict[str, Any], row)) for row in result]

    async def load(
        self, skill_file_id: int, skill_id: int, org_id: int
    ) -> SkillFileDTO | None:
        """Load a file only within its parent-skill and organization scope.

        Args:
            skill_file_id: Primary key of the file to load.
            skill_id: Parent skill that must own the file.
            org_id: Organization that must own the parent skill.

        Returns:
            The matching file, or None when no scoped row exists.
        """
        if skill_file_id <= 0 or skill_id <= 0 or org_id <= 0:
            return None

        sql: LiteralString = """
            SELECT  skill_file.skill_file_id, skill_file.skill_id, skill.org_id,
                    skill_file.path, skill_file.content, skill_file.mime,
                    skill_file.created_on, skill_file.created_by,
                    skill_file.updated_on, skill_file.updated_by
            FROM    skill_file
            JOIN    skill ON skill.skill_id = skill_file.skill_id
            WHERE   skill_file.skill_file_id = %s
                AND skill_file.skill_id = %s
                AND skill.org_id = %s
        """
        result = await self.execute_query(sql, (skill_file_id, skill_id, org_id))
        if result:
            return SkillFileDTO.from_dict(cast(dict[str, Any], result[0]))
        return None

    async def save(self, skill_file: SkillFileDTO) -> dict[str, Any]:
        """Insert or update a file without changing its parent skill.

        Args:
            skill_file: File data and parent ownership scope to persist.

        Returns:
            The file mapping, including its generated or verified ID.

        Raises:
            ValueError: If the parent is invalid or no row matches the scope.
        """
        if skill_file.skill_id <= 0 or skill_file.org_id <= 0:
            raise ValueError(
                "Cannot save skill file: parent skill is outside the requested "
                "ownership scope."
            )

        insert: LiteralString = """
            INSERT INTO skill_file (
                skill_id, path, content, mime, created_on, created_by,
                updated_on, updated_by
            )
            SELECT  %(skill_id)s, %(path)s, %(content)s, %(mime)s,
                    %(created_on)s, %(created_by)s, %(updated_on)s, %(updated_by)s
            FROM    skill
            WHERE   skill.skill_id = %(skill_id)s
                AND skill.org_id = %(org_id)s
            RETURNING skill_file_id
        """
        update: LiteralString = """
            UPDATE skill_file SET
                path = %(path)s,
                content = %(content)s,
                mime = %(mime)s,
                updated_on = %(updated_on)s,
                updated_by = %(updated_by)s
            WHERE skill_file.skill_file_id = %(skill_file_id)s
                AND skill_file.skill_id = %(skill_id)s
                AND EXISTS (
                    SELECT 1 FROM skill
                    WHERE skill.skill_id = skill_file.skill_id
                        AND skill.org_id = %(org_id)s
                )
            RETURNING skill_file_id
        """
        values = skill_file.to_dict()
        sql = update if skill_file.skill_file_id > 0 else insert
        result = await self.execute_query(sql, values)
        if not result:
            raise ValueError(
                "Cannot save skill file: record does not exist or is outside the "
                "requested ownership scope."
            )

        values["skill_file_id"] = cast(dict[str, Any], result[0])["skill_file_id"]
        return values

    async def delete(self, skill_file_id: int, skill_id: int, org_id: int) -> bool:
        """Delete a file only within its parent-skill and organization scope.

        Args:
            skill_file_id: Primary key of the file to delete.
            skill_id: Parent skill that must own the file.
            org_id: Organization that must own the parent skill.

        Returns:
            True when a matching file was deleted, otherwise False.
        """
        if skill_file_id <= 0 or skill_id <= 0 or org_id <= 0:
            return False

        sql: LiteralString = """
            DELETE FROM skill_file
            WHERE skill_file.skill_file_id = %s
                AND skill_file.skill_id = %s
                AND EXISTS (
                    SELECT 1 FROM skill
                    WHERE skill.skill_id = skill_file.skill_id
                        AND skill.org_id = %s
                )
            RETURNING skill_file_id
        """
        result = await self.execute_query(sql, (skill_file_id, skill_id, org_id))
        return bool(result)
