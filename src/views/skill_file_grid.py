from typing import Any

from nicegui import ui
from nicegui.elements.aggrid import AgGrid
from nicegui.observables import ObservableList
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.viewmodels.skill_file import SkillFileViewModel
from src.views.dialogs.skill_file_dialog import SkillFileDialog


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


class SkillFileGrid(View):
    """Display metadata for skill files and open selected files for editing."""

    def __init__(self, vm: ViewModel) -> None:
        """Build a selectable grid for the supplied skill-file list.

        Args:
            vm: List view model providing file rows and selection state.
        """
        super().__init__(vm)

        self.skill_files = self.vm.get("skill_files")
        if isinstance(self.skill_files, ObservableList):
            self.skill_files.on_change(self._update_grid)

        self.grid = self._build_grid()

    @staticmethod
    def _metadata_rows(rows: Any) -> list[dict[str, Any]]:
        """Return file rows without binary content.

        Args:
            rows: Observable skill-file rows.

        Returns:
            Rows containing metadata only.
        """
        return [
            {key: value for key, value in row.items() if key != "content"}
            for row in rows or []
            if isinstance(row, dict)
        ]

    def _build_grid(self) -> AgGrid:
        """Create the skill-file grid and connect edit and selection events.

        Returns:
            The configured skill-file grid.
        """
        columns = [
            {
                "headerName": "Edit",
                "field": "skill_file_id",
                "width": 50,
                ":cellRenderer": """
                (params) => {
                    const btn = document.createElement('button');
                    btn.innerText = '✏️';
                    btn.style.cssText = 'cursor:pointer; padding:2px 8px;';
                    btn.addEventListener('click', () => {
                        emitEvent('skill-file-row-edit', params.data);
                    });
                    return btn;
                }
                """,
            },
            {
                "headerName": "Path",
                "field": "path",
                "sortable": True,
                "align": "left",
                "filter": "agTextColumnFilter",
            },
            {
                "headerName": "MIME Type",
                "field": "mime",
                "sortable": True,
                "align": "left",
                "filter": "agTextColumnFilter",
            },
            {
                "headerName": "Updated On",
                "field": "updated_on",
                "sortable": True,
            },
        ]
        grid_def = {
            "columnDefs": columns,
            "rowData": self._metadata_rows(self.skill_files),
            "rowSelection": {
                "mode": "singleRow",
                "checkboxes": False,
                "enableClickSelection": True,
            },
            ":getRowId": "(params) => String(params.data.skill_file_id)",
        }
        ui.on("skill-file-row-edit", self._on_edit)

        grid = ui.aggrid(grid_def, theme="balham").classes("w-full h-full")
        grid.on("selectionChanged", self._row_selection_changed)
        return grid

    async def _update_grid(self) -> None:
        """Refresh grid rows and restore the current selection."""
        await self.grid.run_grid_method(
            "setGridOption", "rowData", self._metadata_rows(self.skill_files)
        )

        skill_file_id = _positive_id(self.vm.get("selected_id", 0))
        if skill_file_id:
            await self.grid.run_row_method(str(skill_file_id), "setSelected", True)

    async def _on_edit(self, event: Any) -> None:
        """Load and display the file associated with an edit-button event.

        Args:
            event: NiceGUI event containing the selected file row.
        """
        row_data = event.args
        if not isinstance(row_data, dict):
            return

        skill_file_id = _positive_id(row_data.get("skill_file_id"))
        skill_id = _positive_id(row_data.get("skill_id"))
        org_id = _positive_id(row_data.get("org_id"))
        current_skill_id = _positive_id(self.vm.get("skill_id", 0))
        current_org_id = _positive_id(self.vm.get("org_id", 0))
        if (
            not skill_file_id
            or skill_id != current_skill_id
            or org_id != current_org_id
        ):
            ui.notify("The selected skill file could not be loaded.", type="negative")
            return

        file_vm = SkillFileViewModel(skill_id=skill_id, org_id=org_id)
        try:
            await file_vm.call(
                "load",
                skill_file_id=skill_file_id,
                skill_id=skill_id,
                org_id=org_id,
            )
        except Exception as ex:
            ui.notify(f"The skill file could not be loaded: {ex}", type="negative")
            return
        if (
            file_vm.skill_file_id != skill_file_id
            or file_vm.skill_id != skill_id
            or file_vm.org_id != org_id
        ):
            ui.notify("The selected skill file could not be loaded.", type="negative")
            return

        dialog = SkillFileDialog(file_vm)
        if await dialog.show() == "save" and (
            _positive_id(self.vm.get("skill_id", 0)) == skill_id
            and _positive_id(self.vm.get("org_id", 0)) == org_id
        ):
            try:
                await self.vm.call("load", skill_id=skill_id, org_id=org_id)
            except Exception as ex:
                ui.notify(f"Skill files could not be loaded: {ex}", type="negative")

    async def _row_selection_changed(self, _event: Any) -> None:
        """Update list-view-model selection after a grid selection change.

        Args:
            _event: Grid selection event.
        """
        skill_id = _positive_id(self.vm.get("skill_id", 0))
        org_id = _positive_id(self.vm.get("org_id", 0))
        row = await self.grid.get_selected_row()
        file_id = 0
        if isinstance(row, dict):
            row_skill_id = _positive_id(row.get("skill_id"))
            row_org_id = _positive_id(row.get("org_id"))
            if row_skill_id == skill_id and row_org_id == org_id:
                file_id = _positive_id(row.get("skill_file_id"))
        await self.vm.call(
            "skill_file_selected",
            skill_file_id=file_id,
            skill_id=skill_id,
            org_id=org_id,
        )
