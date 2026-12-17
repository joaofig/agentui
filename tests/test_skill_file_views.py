import asyncio
import unittest
from inspect import signature
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.skill_file import SkillFileDTO
from src.viewmodels.skill_file_list import SkillFileListViewModel
from src.views.dialogs.skill_file_dialog import SkillFileDialog
from src.views.skill_file_grid import SkillFileGrid
from src.views.skill_file_panel import SkillFilePanel
from src.views.skill_grid import SkillGrid
from src.views.skill_panel import SkillPanel


class SkillFileViewContractTests(unittest.TestCase):
    def test_file_views_accept_generic_view_models(self) -> None:
        """Keep skill-file view constructors independent of concrete models."""
        for view in (SkillFileDialog, SkillFileGrid, SkillFilePanel):
            with self.subTest(view=view.__name__):
                self.assertIs(
                    signature(view.__init__).parameters["vm"].annotation, ViewModel
                )


class SkillPanelLayoutTests(unittest.TestCase):
    def test_skill_grid_and_files_use_top_and_bottom_splitter_panes(self) -> None:
        """Place the skills grid above the selected skill's file panel."""
        current_pane = [None]
        placements: dict[str, str | None] = {}

        def make_context(*_args: object, **_kwargs: object) -> Mock:
            context = Mock()
            context.classes.return_value = context
            context.props.return_value = context
            context.bind_enabled.return_value = context
            context.__enter__ = Mock(return_value=context)
            context.__exit__ = Mock(return_value=False)
            return context

        before_pane = make_context()
        before_pane.__enter__.side_effect = lambda: (
            current_pane.__setitem__(0, "top") or before_pane
        )
        before_pane.__exit__.side_effect = lambda *_: current_pane.__setitem__(0, None)
        after_pane = make_context()
        after_pane.__enter__.side_effect = lambda: (
            current_pane.__setitem__(0, "bottom") or after_pane
        )
        after_pane.__exit__.side_effect = lambda *_: current_pane.__setitem__(0, None)

        splitter = make_context()
        splitter.before = before_pane
        splitter.after = after_pane
        splitter.__enter__.return_value = splitter

        def make_grid(*_args: object) -> Mock:
            placements["grid"] = current_pane[0]
            return Mock()

        def make_file_panel(*_args: object) -> Mock:
            placements["file_panel"] = current_pane[0]
            return Mock()

        with (
            patch("src.views.skill_panel.ui.row", side_effect=make_context),
            patch("src.views.skill_panel.ui.column", side_effect=make_context),
            patch("src.views.skill_panel.ui.button", side_effect=make_context),
            patch("src.views.skill_panel.ui.tooltip"),
            patch(
                "src.views.skill_panel.ui.splitter", return_value=splitter
            ) as splitter_factory,
            patch("src.views.skill_panel.SkillGrid", side_effect=make_grid),
            patch("src.views.skill_panel.SkillFilePanel", side_effect=make_file_panel),
        ):
            panel = SkillPanel(Mock(), Mock())

        splitter_factory.assert_called_once_with(value=50, horizontal=True)
        self.assertEqual(placements, {"grid": "top", "file_panel": "bottom"})
        self.assertIsNotNone(panel.grid)
        self.assertIsNotNone(panel.skill_file_panel)


class SkillFileDialogTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def create_dialog(
        *, path: object = "docs/guide.txt", skill_id: object = 42, org_id: object = 3
    ) -> tuple[SkillFileDialog, Mock, dict[str, object]]:
        """Create a dialog shell backed by a mock skill-file model."""
        values: dict[str, object] = {
            "path": path,
            "skill_id": skill_id,
            "org_id": org_id,
            "content": b"old content",
        }
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: values.get(name, default)
        vm.set.side_effect = lambda name, value: values.__setitem__(name, value)
        vm.call = AsyncMock()

        dialog = SkillFileDialog.__new__(SkillFileDialog)
        dialog.vm = vm
        dialog.dialog = Mock()
        dialog.upload_label = Mock()
        return dialog, vm, values

    async def test_upload_preserves_arbitrary_binary_and_empty_content(self) -> None:
        """Store the upload bytes exactly without text decoding."""
        dialog, vm, values = self.create_dialog()
        upload = Mock(name="archive.bin")
        upload.name = "archive.bin"
        upload.read = AsyncMock(return_value=b"\x00\xff\x80")

        await dialog._on_upload(SimpleNamespace(file=upload))

        self.assertEqual(values["content"], b"\x00\xff\x80")
        upload.read.assert_awaited_once_with()
        dialog.upload_label.set_text.assert_called_once_with("Uploaded archive.bin")

        upload.read.return_value = b""
        await dialog._on_upload(SimpleNamespace(file=upload))
        self.assertEqual(values["content"], b"")

    async def test_upload_failure_keeps_existing_content(self) -> None:
        """Leave the model unchanged when an uploaded file cannot be read."""
        dialog, _, values = self.create_dialog()
        upload = Mock(name="broken.bin")
        upload.name = "broken.bin"
        upload.read = AsyncMock(side_effect=OSError("read failed"))

        with patch("src.views.dialogs.skill_file_dialog.ui.notify") as notify:
            await dialog._on_upload(SimpleNamespace(file=upload))

        self.assertEqual(values["content"], b"old content")
        notify.assert_called_once_with(
            "The uploaded skill file could not be read.", type="negative"
        )

    async def test_save_validates_metadata_and_persists_on_success(self) -> None:
        """Trim the path, persist the file, and submit only after success."""
        dialog, vm, values = self.create_dialog(path=" docs/guide.txt ")

        with patch("src.views.dialogs.skill_file_dialog.ui.notify"):
            await dialog.save()

        self.assertEqual(values["path"], "docs/guide.txt")
        vm.call.assert_awaited_once_with("save")
        dialog.dialog.submit.assert_called_once_with("save")

    async def test_save_rejects_missing_path_or_invalid_scope(self) -> None:
        """Keep invalid file metadata from reaching the view model."""
        for invalid in ({"path": "  "}, {"skill_id": 0}, {"org_id": "bad"}):
            with self.subTest(invalid=invalid):
                dialog, vm, _ = self.create_dialog(**invalid)
                with patch("src.views.dialogs.skill_file_dialog.ui.notify") as notify:
                    await dialog.save()

                notify.assert_called_once()
                vm.call.assert_not_awaited()
                dialog.dialog.submit.assert_not_called()

    async def test_save_keeps_dialog_open_when_persistence_fails(self) -> None:
        """Report persistence errors without submitting the dialog."""
        dialog, vm, _ = self.create_dialog()
        vm.call.side_effect = RuntimeError("database unavailable")

        with patch("src.views.dialogs.skill_file_dialog.ui.notify") as notify:
            await dialog.save()

        notify.assert_called_once_with(
            "The skill file could not be saved: database unavailable",
            type="negative",
        )
        dialog.dialog.submit.assert_not_called()


class SkillFileGridTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def create_grid() -> tuple[SkillFileGrid, Mock]:
        """Create a grid shell with a mock list view model."""
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: {
            "skill_id": 42,
            "org_id": 3,
            "selected_id": 0,
        }.get(name, default)
        vm.call = AsyncMock()
        grid = SkillFileGrid.__new__(SkillFileGrid)
        grid.vm = vm
        grid.grid = Mock()
        grid.grid.get_selected_row = AsyncMock()
        return grid, vm

    def test_metadata_rows_never_include_binary_content(self) -> None:
        """Retain display metadata while excluding the binary payload."""
        rows = SkillFileGrid._metadata_rows(
            [
                {
                    "skill_file_id": 7,
                    "skill_id": 42,
                    "org_id": 3,
                    "path": "docs/guide.txt",
                    "content": b"private bytes",
                }
            ]
        )

        self.assertEqual(
            rows,
            [
                {
                    "skill_file_id": 7,
                    "skill_id": 42,
                    "org_id": 3,
                    "path": "docs/guide.txt",
                }
            ],
        )
        self.assertNotIn("content", rows[0])

    async def test_selection_updates_the_file_and_parent_scope(self) -> None:
        """Send the selected row to the scoped list view model."""
        grid, vm = self.create_grid()
        grid.grid.get_selected_row.return_value = {
            "skill_file_id": 7,
            "skill_id": 42,
            "org_id": 3,
        }

        await grid._row_selection_changed(Mock())

        vm.call.assert_awaited_once_with(
            "skill_file_selected", skill_file_id=7, skill_id=42, org_id=3
        )

    async def test_selection_clears_for_a_row_outside_the_parent_scope(self) -> None:
        """Do not select a row whose parent or organization differs."""
        grid, vm = self.create_grid()
        grid.grid.get_selected_row.return_value = {
            "skill_file_id": 7,
            "skill_id": 43,
            "org_id": 3,
        }

        await grid._row_selection_changed(Mock())

        vm.call.assert_awaited_once_with(
            "skill_file_selected", skill_file_id=0, skill_id=42, org_id=3
        )

    async def test_edit_rejects_a_row_outside_current_scope(self) -> None:
        """Reject cross-parent edit events before loading a file model."""
        grid, _ = self.create_grid()
        event = SimpleNamespace(args={"skill_file_id": 7, "skill_id": 42, "org_id": 4})

        with (
            patch("src.views.skill_file_grid.SkillFileViewModel") as vm_class,
            patch("src.views.skill_file_grid.SkillFileDialog") as dialog_class,
            patch("src.views.skill_file_grid.ui.notify") as notify,
        ):
            await grid._on_edit(event)

        vm_class.assert_not_called()
        dialog_class.assert_not_called()
        notify.assert_called_once()

    async def test_edit_loads_the_scoped_file_and_reloads_after_save(self) -> None:
        """Load file content on demand and refresh only the same parent scope."""
        grid, vm = self.create_grid()
        event = SimpleNamespace(args={"skill_file_id": 7, "skill_id": 42, "org_id": 3})
        file_vm = Mock(skill_file_id=7, skill_id=42, org_id=3)
        file_vm.call = AsyncMock()
        dialog = Mock()
        dialog.show = AsyncMock(return_value="save")

        with (
            patch(
                "src.views.skill_file_grid.SkillFileViewModel", return_value=file_vm
            ) as vm_class,
            patch(
                "src.views.skill_file_grid.SkillFileDialog", return_value=dialog
            ) as dialog_class,
        ):
            await grid._on_edit(event)

        vm_class.assert_called_once_with(skill_id=42, org_id=3)
        file_vm.call.assert_awaited_once_with(
            "load", skill_file_id=7, skill_id=42, org_id=3
        )
        dialog_class.assert_called_once_with(file_vm)
        vm.call.assert_awaited_once_with("load", skill_id=42, org_id=3)

    async def test_edit_does_not_reload_after_parent_selection_changes(self) -> None:
        """Avoid reloading a stale parent after an edit dialog closes."""
        grid, vm = self.create_grid()
        event = SimpleNamespace(args={"skill_file_id": 7, "skill_id": 42, "org_id": 3})
        file_vm = Mock(skill_file_id=7, skill_id=42, org_id=3)
        file_vm.call = AsyncMock()
        dialog = Mock()

        async def change_scope() -> str:
            grid.vm.get.side_effect = lambda name, default=None: {
                "skill_id": 43,
                "org_id": 3,
                "selected_id": 0,
            }.get(name, default)
            return "save"

        dialog.show = AsyncMock(side_effect=change_scope)
        with (
            patch("src.views.skill_file_grid.SkillFileViewModel", return_value=file_vm),
            patch("src.views.skill_file_grid.SkillFileDialog", return_value=dialog),
        ):
            await grid._on_edit(event)

        vm.call.assert_not_awaited()


class SkillFilePanelTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def create_panel(
        *, skill_id: int = 42, org_id: int = 3, selected_id: int = 7
    ) -> tuple[SkillFilePanel, Mock, dict[str, object]]:
        """Create a panel shell with a mock list view model."""
        values: dict[str, object] = {
            "skill_id": skill_id,
            "org_id": org_id,
            "selected_id": selected_id,
        }
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: values.get(name, default)
        vm.call = AsyncMock()
        panel = SkillFilePanel.__new__(SkillFilePanel)
        panel.vm = vm
        panel._requested_scope = (skill_id, org_id)
        panel._scope_generation = 0
        panel._load_lock = asyncio.Lock()
        return panel, vm, values

    async def test_set_skill_loads_or_clears_the_current_parent_scope(self) -> None:
        """Load a selected skill and clear its file list when deselected."""
        panel, vm, _ = self.create_panel(skill_id=0)

        await panel.set_skill(42, 3)
        await panel.set_skill(0, 3)

        self.assertEqual(
            vm.call.await_args_list,
            [
                call("load", skill_id=42, org_id=3),
                call("load", skill_id=0, org_id=3),
            ],
        )
        self.assertEqual(panel._requested_scope, (0, 3))

    async def test_scope_loads_are_serialized_and_end_in_latest_selection(self) -> None:
        """Serialize concurrent selection loads so the latest parent wins."""
        panel, vm, _ = self.create_panel(skill_id=0)
        started = asyncio.Event()
        release = asyncio.Event()
        call_count = 0

        async def load(*_args: object, **_kwargs: object) -> None:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                started.set()
                await release.wait()

        vm.call.side_effect = load
        first_load = asyncio.create_task(panel.set_skill(42, 3))
        await started.wait()
        second_load = asyncio.create_task(panel.set_skill(43, 3))
        release.set()
        await asyncio.gather(first_load, second_load)

        self.assertEqual(
            vm.call.await_args_list,
            [
                call("load", skill_id=42, org_id=3),
                call("load", skill_id=43, org_id=3),
            ],
        )
        self.assertEqual(panel._requested_scope, (43, 3))

    async def test_add_creates_and_reloads_only_the_active_skill(self) -> None:
        """Create a file in the selected scope and refresh its rows."""
        panel, vm, _ = self.create_panel()
        dialog = Mock()
        dialog.show = AsyncMock(return_value="save")

        with (
            patch("src.views.skill_file_panel.SkillFileViewModel") as vm_class,
            patch("src.views.skill_file_panel.SkillFileDialog", return_value=dialog),
        ):
            await panel._add_file()

        vm_class.assert_called_once_with(skill_id=42, org_id=3)
        vm.call.assert_awaited_once_with("load", skill_id=42, org_id=3)

    async def test_add_requires_a_selected_skill(self) -> None:
        """Do not open an editor without a positive parent scope."""
        panel, vm, _ = self.create_panel(skill_id=0)

        with (
            patch("src.views.skill_file_panel.SkillFileDialog") as dialog_class,
            patch("src.views.skill_file_panel.ui.notify") as notify,
        ):
            await panel._add_file()

        dialog_class.assert_not_called()
        vm.call.assert_not_awaited()
        notify.assert_called_once_with(
            "Select a skill before adding a file.", type="negative"
        )

    async def test_delete_uses_confirmation_and_exact_scope(self) -> None:
        """Delete the selected file only after confirmation and refresh in scope."""
        panel, vm, values = self.create_panel()
        dialog = Mock()
        dialog.show = AsyncMock(return_value="delete")

        async def delete(*_args: object, **_kwargs: object) -> None:
            values["selected_id"] = 0

        vm.call.side_effect = delete
        with patch(
            "src.views.skill_file_panel.DeleteWarningDialog", return_value=dialog
        ):
            await panel._delete_file()

        vm.call.assert_awaited_once_with(
            "delete", skill_file_id=7, skill_id=42, org_id=3
        )
        dialog.close.assert_called_once()

    async def test_delete_failure_keeps_selection_and_reports_error(self) -> None:
        """Report scoped deletion errors without clearing the selected file."""
        panel, vm, _ = self.create_panel()
        vm.call.side_effect = RuntimeError("file is in use")
        dialog = Mock()
        dialog.show = AsyncMock(return_value="delete")

        with (
            patch(
                "src.views.skill_file_panel.DeleteWarningDialog", return_value=dialog
            ),
            patch("src.views.skill_file_panel.ui.notify") as notify,
        ):
            await panel._delete_file()

        notify.assert_called_once_with(
            "The skill file could not be deleted: file is in use", type="negative"
        )
        dialog.close.assert_called_once()

    async def test_refresh_reloads_only_current_parent(self) -> None:
        """Refresh the files for the currently selected skill and organization."""
        panel, vm, _ = self.create_panel()

        await panel._load_files()

        vm.call.assert_awaited_once_with("load", skill_id=42, org_id=3)


class SkillSelectionIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_skill_grid_forwards_selected_and_cleared_scope(self) -> None:
        """Propagate selected skill IDs to the file-panel callback."""
        vm = Mock()
        vm.get.return_value = 3
        vm.call = AsyncMock()
        grid = SkillGrid.__new__(SkillGrid)
        grid.vm = vm
        grid.grid = Mock()
        grid.grid.get_selected_row = AsyncMock(
            return_value={"skill_id": 42, "org_id": 3}
        )
        grid.on_selection_changed = AsyncMock()

        await grid._row_selection_changed(Mock())

        vm.call.assert_awaited_once_with("skill_selected", skill_id=42, org_id=3)
        grid.on_selection_changed.assert_awaited_once_with(42, 3)

        vm.call.reset_mock()
        grid.grid.get_selected_row.return_value = None
        grid.on_selection_changed.reset_mock()
        await grid._row_selection_changed(Mock())
        grid.on_selection_changed.assert_awaited_once_with(0, 3)

    async def test_skill_panel_sends_selection_to_file_panel(self) -> None:
        """Connect selection changes to the skill-file list scope."""
        panel = SkillPanel.__new__(SkillPanel)
        panel.skill_file_panel = Mock()
        panel.skill_file_panel.set_skill = AsyncMock()

        await panel._on_skill_selected(42, 3)

        panel.skill_file_panel.set_skill.assert_awaited_once_with(42, 3)

    async def test_selected_skill_changes_and_deselection_load_scoped_files(
        self,
    ) -> None:
        """Load and clear file rows through the connected selection handlers."""
        skill_file_vm = SkillFileListViewModel()
        repository = Mock()

        def files_for_skill(skill_id: int, org_id: int) -> list[SkillFileDTO]:
            return [
                SkillFileDTO(
                    skill_file_id=skill_id,
                    skill_id=skill_id,
                    org_id=org_id,
                    path=f"skills/{skill_id}.md",
                    content=b"skill instructions",
                    mime="text/markdown",
                )
            ]

        repository.list = AsyncMock(side_effect=files_for_skill)
        skill_file_vm.repository = repository

        async def dispatch_file_action(action: str, **kwargs: object) -> None:
            await skill_file_vm._on_call(action, **kwargs)

        skill_file_vm.call = AsyncMock(side_effect=dispatch_file_action)
        file_panel = SkillFilePanel.__new__(SkillFilePanel)
        file_panel.vm = skill_file_vm
        file_panel._requested_scope = (0, 3)
        file_panel._scope_generation = 0
        file_panel._load_lock = asyncio.Lock()

        panel = SkillPanel.__new__(SkillPanel)
        panel.skill_file_panel = file_panel

        skill_vm = Mock()
        skill_vm.get.side_effect = lambda name, default=None: {"org_id": 3}.get(
            name, default
        )
        skill_vm.call = AsyncMock()
        grid = SkillGrid.__new__(SkillGrid)
        grid.vm = skill_vm
        grid.on_selection_changed = panel._on_skill_selected
        grid.grid = Mock()
        grid.grid.get_selected_row = AsyncMock(
            return_value={"skill_id": 42, "org_id": 3}
        )

        await grid._row_selection_changed(Mock())

        self.assertEqual(skill_file_vm.skill_id, 42)
        self.assertEqual([row["skill_id"] for row in skill_file_vm.skill_files], [42])

        grid.grid.get_selected_row.return_value = {"skill_id": 43, "org_id": 3}
        await grid._row_selection_changed(Mock())

        self.assertEqual(skill_file_vm.skill_id, 43)
        self.assertEqual([row["skill_id"] for row in skill_file_vm.skill_files], [43])

        grid.grid.get_selected_row.return_value = None
        await grid._row_selection_changed(Mock())

        self.assertEqual(skill_file_vm.skill_id, 0)
        self.assertEqual(list(skill_file_vm.skill_files), [])
        repository.list.assert_has_awaits(
            [call(skill_id=42, org_id=3), call(skill_id=43, org_id=3)]
        )


if __name__ == "__main__":
    unittest.main()
