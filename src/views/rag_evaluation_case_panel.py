from typing import Any

from nicegui import ui
from nicegui.observables import ObservableDict
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.viewmodels.rag_evaluation_case import RagEvaluationCaseViewModel
from src.views.dialogs.delete_warning_dialog import DeleteWarningDialog
from src.views.dialogs.rag_evaluation_case_dialog import RagEvaluationCaseDialog
from src.views.rag_evaluation_case_grid import RagEvaluationCaseGrid


class RagEvaluationCasePanel(View):
    """Provide evaluation-case actions and the case grid."""

    def __init__(self, vm: ViewModel) -> None:
        """Build the evaluation-case panel for the supplied list view model.

        Args:
            vm: List view model that backs the grid and panel actions.
        """
        super().__init__(vm)

        with ui.row().classes("w-full h-full"):
            with ui.column().classes("h-full flex-none"):
                with (
                    ui.button(icon="add", on_click=self._add_case)
                    .classes("text-xs")
                    .props("padding=xs")
                ):
                    ui.tooltip("Add Evaluation Case")

                with (
                    ui.button(icon="delete", on_click=self._delete_case)
                    .bind_enabled(vm, "delete_enabled")
                    .classes("text-xs")
                    .props("padding=xs color=red")
                ):
                    ui.tooltip("Delete Evaluation Case")

                with (
                    ui.button(icon="refresh", on_click=self._load_cases)
                    .classes("text-xs")
                    .props("padding=xs")
                ):
                    ui.tooltip("Refresh")

            with ui.column().classes("h-full flex-1 min-w-0"):
                with ui.row().classes("w-full items-center"):
                    with (
                        ui.button(
                            "Run direct RAG",
                            icon="play_arrow",
                            on_click=self._run_selected_case,
                        )
                        .bind_enabled(vm, "run_enabled")
                        .props("color=primary")
                    ):
                        ui.tooltip(
                            "Run retrieval, answer generation, and RAGAs scoring"
                        )
                    ui.label(
                        "Direct-RAG evaluation; not a ChatAgent or web-search "
                        "evaluation."
                    )
                    ui.label("").bind_text(vm, "run_progress")
                    ui.label("").bind_text(vm, "run_error").classes("text-negative")
                    options = vm.get("execution_options")
                    self.history_select = ui.select(
                        options=options,
                        value=vm.get("selected_execution_id", 0),
                        label="Execution history",
                        on_change=self._on_execution_changed,
                    ).classes("min-w-56")
                    self.history_select.bind_value(vm, "selected_execution_id")
                    if isinstance(options, ObservableDict):
                        options.on_change(self._update_history_options)

                with ui.row().classes("w-full h-1/2 min-h-0"):
                    self.grid = RagEvaluationCaseGrid(vm)
                ui.textarea(label="Execution details", value="").classes(
                    "w-full flex-1"
                ).props("readonly autogrow rows=8").bind_value(vm, "result_details")

    async def _run_selected_case(self) -> None:
        """Start one awaited evaluation through the case-list view model."""
        try:
            await self.vm.call("run")
        except Exception as error:
            ui.notify(
                "The direct-RAG evaluation could not be started "
                f"({type(error).__name__}).",
                type="negative",
            )

    async def _on_execution_changed(self, event: Any) -> None:
        """Load the execution and metrics selected in the history control.

        Args:
            event: Select event containing the chosen execution ID.
        """
        try:
            execution_id = int(event.value or 0)
        except TypeError, ValueError, OverflowError:
            return
        await self.vm.call(
            "execution_selected",
            rag_eval_execution_id=execution_id,
        )

    async def _update_history_options(self, event: Any) -> None:
        """Refresh history choices when the observable options map changes.

        Args:
            event: Observable dictionary change event.
        """
        self.history_select.set_options(
            event.sender,
            value=self.vm.get("selected_execution_id", 0),
        )

    def _organization_id(self) -> int:
        """Return the current positive organization ID, or zero if invalid.

        Returns:
            The current organization ID, or zero when it is invalid.
        """
        try:
            value = float(self.vm.get("org_id", 0))
        except TypeError, ValueError, OverflowError:
            return 0
        return int(value) if value.is_integer() and value > 0 else 0

    async def _add_case(self) -> None:
        """Open a dialog to create a case for the current organization."""
        org_id = self._organization_id()
        if not org_id:
            ui.notify("A valid organization ID is required.", type="negative")
            return

        case_vm = RagEvaluationCaseViewModel(org_id=org_id)
        dialog = RagEvaluationCaseDialog(case_vm)
        if await dialog.show() == "save":
            await self._reload_cases(org_id)

    async def _delete_case(self) -> None:
        """Confirm and delete the selected case without losing selection on error."""
        case_id = self.vm.get("selected_id", 0)
        org_id = self._organization_id()
        if not case_id or not org_id:
            ui.notify("Select an evaluation case to delete.", type="negative")
            return

        dialog = DeleteWarningDialog(
            "Are you sure you want to delete this evaluation case?"
        )
        if await dialog.show() != "delete":
            return

        dialog.close()
        try:
            await self.vm.call("delete", rag_eval_case_id=case_id, org_id=org_id)
        except Exception as ex:
            ui.notify(
                f"The evaluation case could not be deleted: {ex}", type="negative"
            )
            return

        if self.vm.get("selected_id") == case_id:
            ui.notify(
                "The selected evaluation case could not be deleted.", type="negative"
            )

    async def _load_cases(self) -> None:
        """Reload cases for the current organization."""
        org_id = self._organization_id()
        if not org_id:
            ui.notify("A valid organization ID is required.", type="negative")
            return
        await self._reload_cases(org_id)

    async def _reload_cases(self, org_id: int) -> None:
        """Refresh an organization only while it remains selected.

        Args:
            org_id: Organization whose cases should be reloaded.
        """
        if self.vm.get("org_id") != org_id:
            return
        try:
            await self.vm.call("load", org_id=org_id)
        except Exception as ex:
            ui.notify(f"Evaluation cases could not be loaded: {ex}", type="negative")
