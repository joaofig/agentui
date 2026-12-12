from typing import Any

from nicegui import ui
from nicegui.elements.aggrid import AgGrid
from nicegui.observables import ObservableList
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.viewmodels.rag_evaluation_case import RagEvaluationCaseViewModel
from src.views.dialogs.rag_evaluation_case_dialog import RagEvaluationCaseDialog


class RagEvaluationCaseGrid(View):
    """Display organization cases with selection and edit actions."""

    def __init__(self, vm: ViewModel) -> None:
        """Build a selectable grid for the supplied case list.

        Args:
            vm: List view model providing case rows and selection state.
        """
        super().__init__(vm)

        self.cases = self.vm.get("cases")
        if isinstance(self.cases, ObservableList):
            self.cases.on_change(self._update_grid)

        self.grid = self._build_grid()

    def _build_grid(self) -> AgGrid:
        """Create the case grid and connect its selection and edit events.

        Returns:
            The configured case grid.
        """
        columns = [
            {
                "headerName": "Edit",
                "field": "rag_eval_case_id",
                "width": 50,
                ":cellRenderer": """
                (params) => {
                    const btn = document.createElement('button');
                    btn.innerText = '✏️';
                    btn.style.cssText = 'cursor:pointer; padding:2px 8px;';
                    btn.addEventListener('click', () => {
                        emitEvent('rag-evaluation-case-row-edit', params.data);
                    });
                    return btn;
                }
                """,
            },
            {
                "headerName": "Title",
                "field": "title",
                "sortable": True,
                "align": "left",
                "filter": "agTextColumnFilter",
            },
            {
                "headerName": "User Input",
                "field": "user_input",
                "sortable": True,
                "align": "left",
                "filter": "agTextColumnFilter",
            },
            {
                "headerName": "Reference",
                "field": "reference",
                "sortable": True,
                "align": "left",
                "filter": "agTextColumnFilter",
            },
            {
                "headerName": "Contexts",
                "field": "reference_contexts",
                "valueGetter": "params.data.reference_contexts?.length ?? 0",
                "sortable": True,
            },
        ]
        grid_def = {
            "columnDefs": columns,
            "rowData": self.cases,
            "rowSelection": {
                "mode": "singleRow",
                "checkboxes": False,
                "enableClickSelection": True,
            },
            ":getRowId": "(params) => String(params.data.rag_eval_case_id)",
        }
        ui.on("rag-evaluation-case-row-edit", self._on_edit)

        grid = ui.aggrid(grid_def, theme="balham").classes("w-full h-full")
        grid.on("selectionChanged", self._row_selection_changed)
        return grid

    async def _update_grid(self) -> None:
        """Refresh grid rows and restore the current selection."""
        await self.grid.run_grid_method("setGridOption", "rowData", self.cases)

        case_id = self.vm.get("selected_id")
        if case_id:
            await self.grid.run_row_method(str(case_id), "setSelected", True)

    async def _on_edit(self, event: Any) -> None:
        """Load and display the case associated with an edit-button event.

        Args:
            event: NiceGUI event containing the selected case row.
        """
        row_data = event.args
        if not isinstance(row_data, dict):
            return

        try:
            org_id = int(row_data["org_id"])
            case_id = int(row_data["rag_eval_case_id"])
            current_org_id = int(self.vm.get("org_id", 0))
        except KeyError, TypeError, ValueError, OverflowError:
            ui.notify(
                "The selected evaluation case could not be loaded.", type="negative"
            )
            return
        if org_id < 1 or case_id < 1 or org_id != current_org_id:
            ui.notify(
                "The selected evaluation case could not be loaded.", type="negative"
            )
            return

        case_vm = RagEvaluationCaseViewModel(org_id=org_id)
        try:
            await case_vm.call("load", rag_eval_case_id=case_id, org_id=org_id)
        except Exception as ex:
            ui.notify(f"The evaluation case could not be loaded: {ex}", type="negative")
            return
        if case_vm.rag_eval_case_id != case_id or case_vm.org_id != org_id:
            ui.notify(
                "The selected evaluation case could not be loaded.", type="negative"
            )
            return

        dialog = RagEvaluationCaseDialog(case_vm)
        if await dialog.show() == "save" and self.vm.get("org_id") == org_id:
            try:
                await self.vm.call("load", org_id=org_id)
            except Exception as ex:
                ui.notify(
                    f"Evaluation cases could not be loaded: {ex}", type="negative"
                )

    async def _row_selection_changed(self, _event: Any) -> None:
        """Update list-view-model selection after a grid selection change.

        Args:
            _event: Grid selection event.
        """
        row = await self.grid.get_selected_row()
        if row:
            await self.vm.call(
                "case_selected",
                rag_eval_case_id=row["rag_eval_case_id"],
                org_id=row["org_id"],
            )
        else:
            await self.vm.call(
                "case_selected",
                rag_eval_case_id=0,
                org_id=self.vm.get("org_id", 1),
            )
