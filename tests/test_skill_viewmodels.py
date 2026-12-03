import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

from src.dtos.skill import SkillDTO
from src.viewmodels.skill import SkillViewModel
from src.viewmodels.skill_list import SkillListViewModel


class SkillViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_skill(self, skill_id: int = 0) -> SkillDTO:
        """Create a skill with representative fields for view-model tests.

        Args:
            skill_id: ID to assign to the skill.

        Returns:
            A populated skill DTO.
        """
        return SkillDTO.model_construct(
            skill_id=skill_id,
            org_id=3,
            name="A skill",
            description="A skill description",
            instructions="Follow these instructions.",
            enabled=True,
            version=2,
            created_on=datetime(2026, 11, 21, 14, 50, tzinfo=UTC),
            created_by="creator",
            updated_on=datetime(2026, 11, 22, 14, 50, tzinfo=UTC),
            updated_by="editor",
        )

    def test_copy_and_to_dto_preserve_skill_fields(self) -> None:
        """Copy DTO data into the view model and convert it back."""
        skill = self.make_skill(skill_id=12)
        view_model = SkillViewModel()

        view_model.copy(skill)
        self.assertEqual(view_model.skill_id, skill.skill_id)
        self.assertEqual(view_model.org_id, skill.org_id)
        self.assertEqual(view_model.name, skill.name)
        self.assertEqual(view_model.description, skill.description)
        self.assertEqual(view_model.instructions, skill.instructions)
        self.assertEqual(view_model.enabled, skill.enabled)
        self.assertEqual(view_model.version, skill.version)
        self.assertEqual(view_model.created_on, skill.created_on)
        self.assertEqual(view_model.created_by, skill.created_by)
        self.assertEqual(view_model.updated_on, skill.updated_on)
        self.assertEqual(view_model.updated_by, skill.updated_by)
        converted = view_model.to_dto()

        self.assertEqual(converted.skill_id, skill.skill_id)
        self.assertEqual(converted.org_id, skill.org_id)
        self.assertEqual(converted.name, skill.name)
        self.assertEqual(converted.description, skill.description)
        self.assertEqual(converted.instructions, skill.instructions)
        self.assertEqual(converted.enabled, skill.enabled)
        self.assertEqual(converted.version, skill.version)
        self.assertEqual(converted.created_on, skill.created_on)
        self.assertEqual(converted.created_by, skill.created_by)

    def test_to_dto_sets_audit_fields_for_new_skill(self) -> None:
        """Set both creation and update audit fields for a new skill."""
        created_on = datetime(2026, 11, 23, 14, 50, tzinfo=UTC)
        updated_on = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = SkillViewModel(
            org_id=3,
            name="A skill",
            description="A skill description",
            instructions="Follow these instructions.",
            enabled=True,
            version=2,
        )

        with (
            patch("src.viewmodels.skill.datetime") as mock_datetime,
            patch(
                "src.viewmodels.skill.get_user_name",
                side_effect=["creator", "editor"],
            ),
        ):
            mock_datetime.now.side_effect = [created_on, updated_on]
            converted = view_model.to_dto()

        self.assertEqual(converted.created_on, created_on)
        self.assertEqual(converted.created_by, "creator")
        self.assertEqual(converted.updated_on, updated_on)
        self.assertEqual(converted.updated_by, "editor")

    def test_to_dto_preserves_creation_audit_fields_for_existing_skill(
        self,
    ) -> None:
        """Keep creation audit fields and refresh update audit fields."""
        skill = self.make_skill(skill_id=12)
        updated_on = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = SkillViewModel()
        view_model.copy(skill)

        with (
            patch("src.viewmodels.skill.datetime") as mock_datetime,
            patch("src.viewmodels.skill.get_user_name", return_value="editor"),
        ):
            mock_datetime.now.return_value = updated_on
            converted = view_model.to_dto()

        self.assertEqual(converted.created_on, skill.created_on)
        self.assertEqual(converted.created_by, skill.created_by)
        self.assertEqual(converted.updated_on, updated_on)
        self.assertEqual(converted.updated_by, "editor")

    def test_from_dict_includes_skill_audit_fields(self) -> None:
        """Hydrate a skill DTO with both domain and inherited audit fields."""
        created_on = datetime(2026, 11, 21, 14, 50, tzinfo=UTC)
        updated_on = datetime(2026, 11, 22, 14, 50, tzinfo=UTC)

        skill = SkillDTO.from_dict(
            {
                "skill_id": 12,
                "org_id": 3,
                "name": "A skill",
                "description": "A skill description",
                "instructions": "Follow these instructions.",
                "enabled": True,
                "version": 2,
                "created_on": created_on,
                "created_by": "creator",
                "updated_on": updated_on,
                "updated_by": "editor",
            }
        )

        self.assertEqual(skill.created_on, created_on)
        self.assertEqual(skill.created_by, "creator")
        self.assertEqual(skill.updated_on, updated_on)
        self.assertEqual(skill.updated_by, "editor")

    async def test_save_persists_skill_and_sets_generated_id(self) -> None:
        """Persist a new skill and copy its generated ID to the view model."""
        repository = AsyncMock()
        repository.save.return_value = {"skill_id": 12}
        view_model = SkillViewModel(
            org_id=3,
            name="A skill",
            description="A skill description",
            instructions="Follow these instructions.",
            enabled=True,
            version=2,
        )

        with (
            patch("src.viewmodels.skill.SkillDTO.log_change") as log_change,
            patch("src.viewmodels.skill.SkillRepository", return_value=repository),
        ):
            await view_model.save()

        self.assertEqual(view_model.skill_id, 12)
        log_change.assert_called_once_with(0)
        repository.save.assert_awaited_once()
        saved_skill = repository.save.await_args.args[0]
        self.assertEqual(saved_skill.name, "A skill")
        self.assertEqual(saved_skill.org_id, 3)

    async def test_save_preserves_id_when_generated_id_is_invalid(self) -> None:
        """Keep the existing ID if the repository returns an invalid ID."""
        for result in (
            {},
            {"skill_id": None},
            {"skill_id": 0},
            {"skill_id": -1},
            {"skill_id": "12"},
        ):
            with self.subTest(result=result):
                repository = AsyncMock()
                repository.save.return_value = result
                view_model = SkillViewModel(skill_id=7, name="A skill")

                with (
                    patch("src.viewmodels.skill.SkillDTO.log_change"),
                    patch(
                        "src.viewmodels.skill.SkillRepository",
                        return_value=repository,
                    ),
                ):
                    await view_model.save()

                self.assertEqual(view_model.skill_id, 7)
                repository.save.assert_awaited_once()

    async def test_save_propagates_repository_error(self) -> None:
        """Propagate errors raised while persisting a skill."""
        repository = AsyncMock()
        repository.save.side_effect = RuntimeError("save failed")
        view_model = SkillViewModel(name="A skill")

        with (
            patch("src.viewmodels.skill.SkillDTO.log_change"),
            patch("src.viewmodels.skill.SkillRepository", return_value=repository),
            self.assertRaisesRegex(RuntimeError, "save failed"),
        ):
            await view_model.save()

        repository.save.assert_awaited_once()

    async def test_load_copies_repository_result(self) -> None:
        """Load a skill by organization and name into the view model."""
        repository = AsyncMock()
        skill = self.make_skill(skill_id=12)
        repository.load.return_value = skill
        view_model = SkillViewModel()

        with patch("src.viewmodels.skill.SkillRepository", return_value=repository):
            await view_model._on_call("load", org_id=3, name="A skill")

        repository.load.assert_awaited_once_with(org_id=3, name="A skill")
        self.assertEqual(view_model.skill_id, 12)
        self.assertEqual(view_model.name, "A skill")

    async def test_load_without_result_preserves_view_model(self) -> None:
        """Leave the current skill unchanged when no result is found."""
        repository = AsyncMock()
        repository.load.return_value = None
        view_model = SkillViewModel()
        view_model.copy(self.make_skill(skill_id=12))

        with patch("src.viewmodels.skill.SkillRepository", return_value=repository):
            await view_model.load()

        repository.load.assert_awaited_once_with(org_id=3, name="A skill")
        self.assertEqual(view_model.skill_id, 12)
        self.assertEqual(view_model.org_id, 3)
        self.assertEqual(view_model.name, "A skill")
        self.assertEqual(view_model.description, "A skill description")

    async def test_load_propagates_repository_error(self) -> None:
        """Propagate errors raised while loading a skill."""
        repository = AsyncMock()
        repository.load.side_effect = RuntimeError("load failed")
        view_model = SkillViewModel(org_id=3, name="A skill")

        with (
            patch("src.viewmodels.skill.SkillRepository", return_value=repository),
            self.assertRaisesRegex(RuntimeError, "load failed"),
        ):
            await view_model.load()

        repository.load.assert_awaited_once_with(org_id=3, name="A skill")

    async def test_copy_action_copies_only_skill_dtos(self) -> None:
        """Dispatch copy actions only when the argument is a skill DTO."""
        view_model = SkillViewModel()
        skill = self.make_skill(skill_id=12)

        await view_model._on_call("copy", skill=skill)
        self.assertEqual(view_model.skill_id, 12)

        await view_model._on_call("copy", skill={"skill_id": 15})
        self.assertEqual(view_model.skill_id, 12)

    async def test_save_action_dispatches_to_save(self) -> None:
        """Dispatch a save action to the save method."""
        view_model = SkillViewModel()
        view_model.save = AsyncMock()

        await view_model._on_call("save")

        view_model.save.assert_awaited_once_with()

    async def test_load_action_without_name_and_unknown_action_do_not_query(
        self,
    ) -> None:
        """Ignore incomplete load and unknown actions without querying."""
        view_model = SkillViewModel()

        with patch("src.viewmodels.skill.SkillRepository") as repository:
            await view_model._on_call("load", org_id=3)
            await view_model._on_call("unknown")

        repository.assert_not_called()


class SkillListViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_skill(self) -> SkillDTO:
        """Create a representative skill DTO for list tests.

        Returns:
            A populated skill DTO.
        """
        return SkillDTO.model_construct(
            skill_id=12,
            org_id=3,
            name="A skill",
            description="A skill description",
            instructions="Follow these instructions.",
            enabled=True,
            version=2,
            created_on=datetime(2026, 11, 21, 14, 50, tzinfo=UTC),
            created_by="creator",
            updated_on=datetime(2026, 11, 22, 14, 50, tzinfo=UTC),
            updated_by="editor",
        )

    async def test_load_replaces_skills_with_repository_results(self) -> None:
        """Load DTOs into the observable skill list."""
        repository = AsyncMock()
        skill = self.make_skill()
        repository.list.return_value = [skill]
        skills = MagicMock()

        with (
            patch(
                "src.viewmodels.skill_list.SkillRepository",
                return_value=repository,
            ),
            patch("src.viewmodels.skill_list.GridList", return_value=skills),
        ):
            view_model = SkillListViewModel()
            await view_model.load(org_id=3)

        repository.list.assert_awaited_once_with(org_id=3)
        skills.replace.assert_called_once_with([skill.to_dict()])
        self.assertEqual(view_model.org_id, 3)

    async def test_delete_removes_selected_skill_and_resets_selection(self) -> None:
        """Delete a selected skill within its organization and reload."""
        repository = AsyncMock()
        skills = MagicMock()

        with (
            patch(
                "src.viewmodels.skill_list.SkillRepository",
                return_value=repository,
            ),
            patch("src.viewmodels.skill_list.GridList", return_value=skills),
        ):
            view_model = SkillListViewModel()
            view_model.selected_id = 12
            view_model.delete_enabled = True
            view_model.org_id = 3
            await view_model._on_call("delete")

        repository.delete.assert_awaited_once_with(skill_id=12, org_id=3)
        repository.list.assert_awaited_once_with(org_id=3)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)


if __name__ == "__main__":
    unittest.main()
