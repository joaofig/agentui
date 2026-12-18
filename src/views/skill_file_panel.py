import asyncio
from typing import Any

from nicegui import ui
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.viewmodels.skill_file import SkillFileViewModel
from src.views.dialogs.delete_warning_dialog import DeleteWarningDialog
from src.views.dialogs.skill_file_dialog import SkillFileDialog
from src.views.skill_file_grid import SkillFileGrid


def _positive_id(value: Any) -> int:
    """Return a positive integer ID, or zero when the value is invalid.

    Args:
        value: Candidate ID value.

    Returns:
        A positive ID when the value is a whole number above zero.
    """
    if isinstance(value, bool):
        return 0
    try:
        number = float(value)
    except TypeError, ValueError, OverflowError:
        return 0
    return int(number) if number.is_integer() and number > 0 else 0


class SkillFilePanel(View):
    """Provide file actions and the skill-file grid for the selected skill."""

    def __init__(self, vm: ViewModel) -> None:
        """Build the skill-file panel for the supplied list view model.

        Args:
            vm: List view model backing the file grid and panel actions.
        """
        super().__init__(vm)
        self._requested_scope = (
            _positive_id(vm.get("skill_id", 0)),
            _positive_id(vm.get("org_id", 0)),
        )
        self._scope_generation = 0
        self._load_lock = asyncio.Lock()

        ui.label("Skill Files").classes("text-base pt-2 font-bold")
        with ui.row().classes("w-full h-full"):
            with ui.column().classes("h-full flex-none"):
                with (
                    ui.button(icon="add", on_click=self._add_file)
                    .classes("text-xs")
                    .props("padding=xs")
                    .bind_enabled(vm, "skill_id")
                ):
                    ui.tooltip("Add Skill File")

                with (
                    ui.button(icon="delete", on_click=self._delete_file)
                    .bind_enabled(vm, "delete_enabled")
                    .classes("text-xs")
                    .props("padding=xs color=red")
                ):
                    ui.tooltip("Delete Skill File")

                # with (
                #     ui.button(icon="refresh", on_click=self._load_files)
                #     .classes("text-xs")
                #     .props("padding=xs")
                # ):
                #     ui.tooltip("Refresh Skill Files")

            with ui.column().classes("h-full flex-1"):
                self.grid = SkillFileGrid(vm)

    async def set_skill(self, skill_id: int, org_id: int) -> None:
        """Load files for the newly selected skill, or clear when deselected.

        Args:
            skill_id: Selected parent skill ID, or zero when deselected.
            org_id: Organization owning the selected parent skill.
        """
        scope = (_positive_id(skill_id), _positive_id(org_id))
        self._requested_scope = scope
        self._scope_generation += 1
        await self._load_scope(scope, self._scope_generation)

    async def _load_scope(self, scope: tuple[int, int], generation: int) -> None:
        """Serialize list loads and skip requests superseded by a new scope.

        Args:
            scope: Parent skill and organization IDs to load.
            generation: Scope generation associated with this request.
        """
        async with self._load_lock:
            if generation != self._scope_generation or scope != self._requested_scope:
                return
            try:
                await self.vm.call("load", skill_id=scope[0], org_id=scope[1])
            except Exception as ex:
                if generation == self._scope_generation:
                    ui.notify(f"Skill files could not be loaded: {ex}", type="negative")

    async def _reload_scope(self, scope: tuple[int, int]) -> None:
        """Reload files only while the same parent selection remains active.

        Args:
            scope: Parent skill and organization IDs to reload.
        """
        if scope != self._requested_scope:
            return
        await self._load_scope(scope, self._scope_generation)

    async def _add_file(self) -> None:
        """Open a dialog to create a file for the currently selected skill."""
        scope = self._requested_scope
        if not all(scope):
            ui.notify("Select a skill before adding a file.", type="negative")
            return

        file_vm = SkillFileViewModel(skill_id=scope[0], org_id=scope[1])
        dialog = SkillFileDialog(file_vm)
        if await dialog.show() == "save":
            await self._reload_scope(scope)

    async def _delete_file(self) -> None:
        """Confirm and delete the selected file in its current parent scope."""
        skill_file_id = _positive_id(self.vm.get("selected_id", 0))
        scope = self._requested_scope
        if not skill_file_id or not all(scope):
            ui.notify("Select a skill file to delete.", type="negative")
            return

        dialog = DeleteWarningDialog("Are you sure you want to delete this skill file?")
        if await dialog.show() != "delete":
            return

        dialog.close()
        if scope != self._requested_scope:
            return
        try:
            await self.vm.call(
                "delete",
                skill_file_id=skill_file_id,
                skill_id=scope[0],
                org_id=scope[1],
            )
        except Exception as ex:
            ui.notify(f"The skill file could not be deleted: {ex}", type="negative")
            return

        if scope != self._requested_scope:
            return
        if _positive_id(self.vm.get("selected_id", 0)) == skill_file_id:
            ui.notify("The selected skill file could not be deleted.", type="negative")

    async def _load_files(self) -> None:
        """Refresh files for the currently selected skill."""
        await self._reload_scope(self._requested_scope)
