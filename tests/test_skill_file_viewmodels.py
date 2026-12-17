import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

from src.dtos.skill_file import SkillFileDTO
from src.viewmodels.skill_file import SkillFileViewModel
from src.viewmodels.skill_file_list import SkillFileListViewModel


class SkillFileViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_file(self, skill_file_id: int = 0) -> SkillFileDTO:
        """Create a representative skill-file DTO for ViewModel tests.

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

    def test_copy_and_to_dto_preserve_file_and_parent_fields(self) -> None:
        """Copy binary content, file attributes, parent, and audit metadata."""
        file = self.make_file(skill_file_id=7)
        view_model = SkillFileViewModel()

        view_model.copy(file)
        converted = view_model.to_dto()

        self.assertEqual(converted.skill_file_id, 7)
        self.assertEqual(converted.skill_id, 42)
        self.assertEqual(converted.org_id, 3)
        self.assertEqual(converted.path, "docs/guide.txt")
        self.assertEqual(converted.content, b"file contents")
        self.assertEqual(converted.mime, "text/plain")
        self.assertEqual(converted.created_on, file.created_on)
        self.assertEqual(converted.created_by, "creator")

    def test_to_dto_stamps_new_file_audit_fields(self) -> None:
        """Assign creation and update metadata to a new file DTO."""
        created_on = datetime(2026, 11, 23, 14, 50, tzinfo=UTC)
        updated_on = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = SkillFileViewModel(skill_id=42, org_id=3)

        with (
            patch("src.viewmodels.skill_file.datetime") as mock_datetime,
            patch(
                "src.viewmodels.skill_file.get_user_name",
                side_effect=["creator", "editor"],
            ),
        ):
            mock_datetime.now.side_effect = [created_on, updated_on]
            file = view_model.to_dto()

        self.assertEqual(file.created_on, created_on)
        self.assertEqual(file.created_by, "creator")
        self.assertEqual(file.updated_on, updated_on)
        self.assertEqual(file.updated_by, "editor")

    async def test_load_passes_file_parent_and_organization_scope(self) -> None:
        """Load the file only through its selected skill and organization."""
        repository = AsyncMock()
        repository.load.return_value = self.make_file(skill_file_id=7)
        with patch(
            "src.viewmodels.skill_file.SkillFileRepository", return_value=repository
        ):
            view_model = SkillFileViewModel()
            await view_model.load(skill_file_id=7, skill_id=42, org_id=3)

        repository.load.assert_awaited_once_with(skill_file_id=7, skill_id=42, org_id=3)
        self.assertEqual(view_model.skill_file_id, 7)
        self.assertEqual(view_model.skill_id, 42)

    async def test_load_without_file_or_parent_does_not_create_repository(self) -> None:
        """Skip repository access unless a file and selected parent exist."""
        with patch("src.viewmodels.skill_file.SkillFileRepository") as repository:
            view_model = SkillFileViewModel()
            await view_model.load(skill_file_id=7, skill_id=0, org_id=3)

        repository.assert_not_called()

    async def test_save_applies_generated_id_and_propagates_errors(self) -> None:
        """Apply an inserted ID and allow persistence errors to reach callers."""
        repository = AsyncMock()
        repository.save.return_value = {"skill_file_id": 7}
        with patch(
            "src.viewmodels.skill_file.SkillFileRepository", return_value=repository
        ):
            view_model = SkillFileViewModel(skill_id=42, org_id=3)
            await view_model.save()
            self.assertEqual(view_model.skill_file_id, 7)

            repository.save.side_effect = RuntimeError("save failed")
            with self.assertRaisesRegex(RuntimeError, "save failed"):
                await view_model.save()

    async def test_on_call_dispatches_copy_load_and_save(self) -> None:
        """Route supported view messages to the matching ViewModel actions."""
        view_model = SkillFileViewModel()
        file = self.make_file(skill_file_id=7)
        view_model.load = AsyncMock()
        view_model.save = AsyncMock()

        await view_model._on_call("copy", skill_file=file)
        await view_model._on_call("load", skill_file_id="7", skill_id="42", org_id="3")
        await view_model._on_call("save")

        self.assertEqual(view_model.skill_file_id, 7)
        view_model.load.assert_awaited_once_with(skill_file_id=7, skill_id=42, org_id=3)
        view_model.save.assert_awaited_once_with()


class SkillFileListViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_file(self, skill_file_id: int = 7) -> SkillFileDTO:
        """Create a file row for list ViewModel tests.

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
        )

    def make_view_model(
        self,
    ) -> tuple[SkillFileListViewModel, MagicMock, AsyncMock]:
        """Create a list ViewModel with mocked grid and repository.

        Returns:
            The list ViewModel, grid mock, and repository mock.
        """
        files = MagicMock()
        repository = AsyncMock()
        with (
            patch("src.viewmodels.skill_file_list.GridList", return_value=files),
            patch(
                "src.viewmodels.skill_file_list.SkillFileRepository",
                return_value=repository,
            ),
            patch.object(SkillFileListViewModel, "subscribe"),
        ):
            view_model = SkillFileListViewModel()
        return view_model, files, repository

    async def test_initialization_sets_empty_parent_and_subscribes(self) -> None:
        """Start without a parent selection and subscribe for list reloads."""
        files = MagicMock()
        repository = AsyncMock()
        with (
            patch("src.viewmodels.skill_file_list.GridList", return_value=files),
            patch(
                "src.viewmodels.skill_file_list.SkillFileRepository",
                return_value=repository,
            ),
            patch.object(SkillFileListViewModel, "subscribe") as subscribe,
        ):
            view_model = SkillFileListViewModel()

        self.assertEqual(view_model.skill_id, 0)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)
        subscribe.assert_called_once_with(
            channel="skill_file_list",
            message="load",
            handler=view_model._on_load,
        )

    async def test_load_lists_only_files_for_selected_parent(self) -> None:
        """Replace grid rows with repository results scoped by parent skill."""
        view_model, files, repository = self.make_view_model()
        skill_files = [self.make_file(), self.make_file(skill_file_id=8)]
        repository.list.return_value = skill_files

        await view_model.load(skill_id=42, org_id=3)

        repository.list.assert_awaited_once_with(skill_id=42, org_id=3)
        files.replace.assert_called_once_with(
            [skill_file.to_dict() for skill_file in skill_files]
        )
        self.assertEqual(view_model.skill_id, 42)
        self.assertEqual(view_model.org_id, 3)

    async def test_load_without_parent_clears_rows_without_repository_call(
        self,
    ) -> None:
        """Never retain or request files when no parent skill is selected."""
        view_model, files, repository = self.make_view_model()
        view_model.selected_id = 7
        view_model.delete_enabled = True

        await view_model.load(skill_id=0, org_id=3)

        repository.list.assert_not_awaited()
        files.replace.assert_called_once_with([])
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_switching_parent_clears_previous_file_selection(self) -> None:
        """Clear the previous file selection when the selected parent changes."""
        view_model, _, repository = self.make_view_model()
        view_model.skill_id = 42
        view_model.selected_id = 7
        view_model.delete_enabled = True
        repository.list.return_value = []

        await view_model.load(skill_id=43, org_id=3)

        self.assertEqual(view_model.skill_id, 43)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_failed_load_preserves_existing_parent_grid_and_selection(
        self,
    ) -> None:
        """Propagate list failures without corrupting the current parent state."""
        view_model, files, repository = self.make_view_model()
        repository.list.side_effect = RuntimeError("list failed")
        view_model.skill_id = 42
        view_model.selected_id = 7
        view_model.delete_enabled = True

        with self.assertRaisesRegex(RuntimeError, "list failed"):
            await view_model.load(skill_id=43, org_id=3)

        self.assertEqual(view_model.skill_id, 42)
        self.assertEqual(view_model.selected_id, 7)
        self.assertTrue(view_model.delete_enabled)
        files.replace.assert_not_called()

    async def test_selection_is_accepted_only_for_current_parent(self) -> None:
        """Select a file only when its row belongs to the loaded parent scope."""
        view_model, _, _ = self.make_view_model()
        view_model.skill_id = 42
        view_model.org_id = 3

        await view_model._on_call(
            "skill_file_selected",
            skill_file_id="7",
            skill_id="42",
            org_id="3",
        )
        self.assertEqual(view_model.selected_id, 7)
        self.assertTrue(view_model.delete_enabled)

        await view_model._on_call(
            "skill_file_selected",
            skill_file_id="8",
            skill_id="43",
            org_id="3",
        )
        self.assertEqual(view_model.selected_id, 7)

    async def test_delete_reloads_only_after_successful_scoped_delete(self) -> None:
        """Reload the current parent's list after a successful scoped delete."""
        view_model, _, repository = self.make_view_model()
        view_model.skill_id = 42
        view_model.org_id = 3
        view_model.selected_id = 7
        view_model.delete_enabled = True
        repository.delete.return_value = True
        repository.list.return_value = []

        await view_model._on_call("delete")

        repository.delete.assert_awaited_once_with(
            skill_file_id=7, skill_id=42, org_id=3
        )
        repository.list.assert_awaited_once_with(skill_id=42, org_id=3)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_delete_miss_preserves_selection_and_does_not_reload(self) -> None:
        """Keep the selected file when the scoped delete finds no row."""
        view_model, _, repository = self.make_view_model()
        view_model.skill_id = 42
        view_model.org_id = 3
        view_model.selected_id = 7
        view_model.delete_enabled = True
        repository.delete.return_value = False

        await view_model._on_call("delete")

        repository.list.assert_not_awaited()
        self.assertEqual(view_model.selected_id, 7)
        self.assertTrue(view_model.delete_enabled)


if __name__ == "__main__":
    unittest.main()
