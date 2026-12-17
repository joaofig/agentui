import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock

from src.dtos.skill_file import SkillFileDTO
from src.models.skill_file import SkillFileModel
from src.repositories.postgres.skill_file import SkillFileRepository


class SkillFileRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def make_file(self, skill_file_id: int = 0) -> SkillFileDTO:
        """Create representative file data for repository tests.

        Args:
            skill_file_id: ID to assign to the file.

        Returns:
            A populated skill-file DTO.
        """
        return SkillFileDTO(
            skill_file_id=skill_file_id,
            skill_id=42,
            org_id=3,
            path="docs/guide.txt",
            content=b"file contents",
            mime="text/plain",
            created_on=datetime(2026, 11, 21, 14, 50, tzinfo=UTC),
            created_by="creator",
            updated_on=datetime(2026, 11, 22, 14, 50, tzinfo=UTC),
            updated_by="editor",
        )

    async def test_list_filters_files_by_parent_and_parent_organization(self) -> None:
        """List files only through the specified skill and organization."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(  # type: ignore[method-assign]
            return_value=[self.make_file(7).to_dict()]
        )

        files = await repository.list(skill_id=42, org_id=3)

        self.assertEqual([file.skill_file_id for file in files], [7])
        sql, params = repository.execute_query.await_args.args
        normalized_sql = " ".join(sql.split())
        self.assertIn("JOIN skill", normalized_sql)
        self.assertIn("skill_file.skill_id = %s", sql)
        self.assertIn("skill.org_id = %s", sql)
        self.assertEqual(params, (42, 3))

    async def test_load_requires_file_parent_and_parent_organization(self) -> None:
        """Load a file with all ownership identifiers in the query scope."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(  # type: ignore[method-assign]
            return_value=[self.make_file(7).to_dict()]
        )

        result = await repository.load(skill_file_id=7, skill_id=42, org_id=3)

        self.assertEqual(result, self.make_file(7))
        sql, params = repository.execute_query.await_args.args
        self.assertIn("skill_file.skill_file_id = %s", sql)
        self.assertIn("skill_file.skill_id = %s", sql)
        self.assertIn("skill.org_id = %s", sql)
        self.assertEqual(params, (7, 42, 3))

    async def test_save_inserts_file_and_returns_generated_id(self) -> None:
        """Insert a file only for a skill owned by its organization."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(  # type: ignore[method-assign]
            return_value=[{"skill_file_id": 7}]
        )
        file = self.make_file()

        result = await repository.save(file)

        self.assertEqual(result["skill_file_id"], 7)
        sql, params = repository.execute_query.await_args.args
        self.assertIn("INSERT INTO skill_file", sql)
        self.assertIn("skill.org_id = %(org_id)s", sql)
        insert_columns = sql.split(")", maxsplit=1)[0]
        self.assertNotIn("skill_file_id", insert_columns)
        self.assertEqual(params["skill_id"], 42)
        self.assertEqual(params["org_id"], 3)
        self.assertEqual(params["content"], b"file contents")

    async def test_save_updates_without_changing_parent_and_checks_ownership(
        self,
    ) -> None:
        """Keep the file's parent fixed and check parent organization on update."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(  # type: ignore[method-assign]
            return_value=[{"skill_file_id": 7}]
        )

        result = await repository.save(self.make_file(skill_file_id=7))

        self.assertEqual(result["skill_file_id"], 7)
        sql, params = repository.execute_query.await_args.args
        self.assertIn("UPDATE skill_file", sql)
        self.assertIn("skill_file.skill_id = %(skill_id)s", sql)
        self.assertIn("skill.org_id = %(org_id)s", sql)
        self.assertNotIn("SET skill_id", sql)
        self.assertEqual(params["skill_file_id"], 7)

    async def test_save_raises_when_scoped_file_or_parent_is_missing(self) -> None:
        """Reject writes when SQL finds no file in the requested ownership scope."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(return_value=[])

        with self.assertRaisesRegex(ValueError, "ownership scope"):
            await repository.save(self.make_file(skill_file_id=7))

    async def test_delete_uses_parent_and_organization_and_reports_match(self) -> None:
        """Delete a file only within its parent skill and organization."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(return_value=[{"skill_file_id": 7}])

        deleted = await repository.delete(skill_file_id=7, skill_id=42, org_id=3)

        self.assertTrue(deleted)
        sql, params = repository.execute_query.await_args.args
        self.assertIn("DELETE FROM skill_file", sql)
        self.assertIn("skill_file.skill_id = %s", sql)
        self.assertIn("skill.org_id = %s", sql)
        self.assertEqual(params, (7, 42, 3))

    async def test_delete_returns_false_when_file_is_not_in_scope(self) -> None:
        """Report a scoped delete miss without claiming a file was removed."""
        repository = SkillFileRepository()
        repository.execute_query = AsyncMock(return_value=[])

        deleted = await repository.delete(skill_file_id=7, skill_id=42, org_id=3)

        self.assertFalse(deleted)

    async def test_model_delegates_file_operations(self) -> None:
        """Delegate all skill-file operations with their parent scope."""
        repository = AsyncMock()
        model = SkillFileModel()
        model.repo = repository
        file = self.make_file(7)

        self.assertIs(
            await model.list(skill_id=42, org_id=3), repository.list.return_value
        )
        self.assertIs(
            await model.load(skill_file_id=7, skill_id=42, org_id=3),
            repository.load.return_value,
        )
        self.assertIs(await model.save(file), repository.save.return_value)
        self.assertIs(
            await model.delete(skill_file_id=7, skill_id=42, org_id=3),
            repository.delete.return_value,
        )

        repository.list.assert_awaited_once_with(42, 3)
        repository.load.assert_awaited_once_with(7, 42, 3)
        repository.save.assert_awaited_once_with(file)
        repository.delete.assert_awaited_once_with(7, 42, 3)


if __name__ == "__main__":
    unittest.main()
