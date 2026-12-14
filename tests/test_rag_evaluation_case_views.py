import unittest
from inspect import signature
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from nicemvvm.viewmodels.view_model import ViewModel

from src.views.dialogs.rag_evaluation_case_dialog import RagEvaluationCaseDialog
from src.views.rag_evaluation_case_grid import RagEvaluationCaseGrid
from src.views.rag_evaluation_case_panel import RagEvaluationCasePanel


class RagEvaluationCaseViewModelContractTests(unittest.TestCase):
    def test_view_constructors_accept_generic_view_models(self) -> None:
        """Keep view constructors independent of specific model classes."""
        for view in (
            RagEvaluationCaseDialog,
            RagEvaluationCaseGrid,
            RagEvaluationCasePanel,
        ):
            with self.subTest(view=view.__name__):
                self.assertIs(
                    signature(view.__init__).parameters["vm"].annotation, ViewModel
                )


class RagEvaluationCaseDialogTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def create_dialog(
        *,
        title: str = "A case",
        user_input: str = "What is the answer?",
        org_id: object = 3,
        contexts_enabled: bool = True,
        contexts: list[str] | None = None,
    ) -> tuple[RagEvaluationCaseDialog, Mock, dict[str, object]]:
        """Create a dialog shell with valid fields and a mock view model."""
        values: dict[str, object] = {
            "title": title,
            "user_input": user_input,
            "org_id": org_id,
        }
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: values.get(name, default)
        vm.set.side_effect = lambda name, value: values.__setitem__(name, value)
        vm.call = AsyncMock()

        dialog = RagEvaluationCaseDialog.__new__(RagEvaluationCaseDialog)
        dialog.vm = vm
        dialog.dialog = Mock()
        dialog.reference_contexts_enabled = contexts_enabled
        dialog.context_inputs = [
            SimpleNamespace(value=context) for context in contexts or []
        ]
        return dialog, vm, values

    async def test_save_validates_required_fields(self) -> None:
        """Reject missing title, user input, and invalid organizations."""
        invalid_values = (
            {"title": "  "},
            {"user_input": "  "},
            {"org_id": 0},
        )
        for invalid in invalid_values:
            with self.subTest(invalid=invalid):
                dialog, vm, _ = self.create_dialog(**invalid)
                with patch(
                    "src.views.dialogs.rag_evaluation_case_dialog.ui.notify"
                ) as notify:
                    await dialog.save()

                notify.assert_called_once()
                vm.call.assert_not_awaited()
                dialog.dialog.submit.assert_not_called()

    async def test_save_preserves_multiline_contexts_and_closes_on_success(
        self,
    ) -> None:
        """Pass independent multiline contexts through unchanged when saving."""
        dialog, vm, values = self.create_dialog(
            contexts=["First line\nsecond line", "", "third passage"]
        )

        with patch("src.views.dialogs.rag_evaluation_case_dialog.ui.notify"):
            await dialog.save()

        self.assertEqual(
            values["reference_contexts"],
            ["First line\nsecond line", "", "third passage"],
        )
        vm.call.assert_awaited_once_with("save")
        dialog.dialog.submit.assert_called_once_with("save")

    async def test_save_distinguishes_null_contexts_from_empty_list(self) -> None:
        """Store None when disabled and an empty list when enabled without rows."""
        for enabled, expected in ((False, None), (True, [])):
            with self.subTest(enabled=enabled):
                dialog, _, values = self.create_dialog(
                    contexts_enabled=enabled, contexts=[]
                )
                with patch("src.views.dialogs.rag_evaluation_case_dialog.ui.notify"):
                    await dialog.save()
                self.assertEqual(values["reference_contexts"], expected)

    async def test_save_keeps_dialog_open_when_persistence_fails(self) -> None:
        """Report persistence failures without closing the editor."""
        dialog, vm, _ = self.create_dialog()
        vm.call.side_effect = RuntimeError("database unavailable")

        with patch("src.views.dialogs.rag_evaluation_case_dialog.ui.notify") as notify:
            await dialog.save()

        notify.assert_called_once_with(
            "The evaluation case could not be saved: database unavailable",
            type="negative",
        )
        dialog.dialog.submit.assert_not_called()


class RagEvaluationCaseGridTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def create_grid() -> tuple[RagEvaluationCaseGrid, Mock]:
        """Create a grid shell with a mock list view model."""
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: {
            "org_id": 3,
            "selected_id": 0,
        }.get(name, default)
        vm.call = AsyncMock()
        grid = RagEvaluationCaseGrid.__new__(RagEvaluationCaseGrid)
        grid.vm = vm
        grid.grid = Mock()
        grid.grid.get_selected_row = AsyncMock()
        return grid, vm

    async def test_selection_updates_the_case_and_organization(self) -> None:
        """Send the selected row to the list view model."""
        grid, vm = self.create_grid()
        grid.grid.get_selected_row.return_value = {
            "rag_eval_case_id": 12,
            "org_id": 3,
        }

        await grid._row_selection_changed(Mock())

        vm.call.assert_awaited_once_with("case_selected", rag_eval_case_id=12, org_id=3)

    async def test_edit_loads_only_the_case_from_the_current_organization(self) -> None:
        """Reject cross-organization edit events before opening a dialog."""
        grid, _ = self.create_grid()
        event = SimpleNamespace(
            args={"rag_eval_case_id": 12, "org_id": 4, "title": "A case"}
        )

        with (
            patch(
                "src.views.rag_evaluation_case_grid.RagEvaluationCaseViewModel"
            ) as vm_class,
            patch(
                "src.views.rag_evaluation_case_grid.RagEvaluationCaseDialog"
            ) as dialog_class,
            patch("src.views.rag_evaluation_case_grid.ui.notify") as notify,
        ):
            await grid._on_edit(event)

        vm_class.assert_not_called()
        dialog_class.assert_not_called()
        notify.assert_called_once()

    async def test_edit_rejects_case_missing_from_repository(self) -> None:
        """Do not open a blank editor when the selected case no longer exists."""
        grid, _ = self.create_grid()
        event = SimpleNamespace(args={"rag_eval_case_id": 12, "org_id": 3})
        case_vm = Mock(rag_eval_case_id=0, org_id=3)
        case_vm.call = AsyncMock()

        with (
            patch(
                "src.views.rag_evaluation_case_grid.RagEvaluationCaseViewModel",
                return_value=case_vm,
            ),
            patch(
                "src.views.rag_evaluation_case_grid.RagEvaluationCaseDialog"
            ) as dialog_class,
            patch("src.views.rag_evaluation_case_grid.ui.notify") as notify,
        ):
            await grid._on_edit(event)

        case_vm.call.assert_awaited_once_with("load", rag_eval_case_id=12, org_id=3)
        dialog_class.assert_not_called()
        notify.assert_called_once()

    async def test_successful_edit_reloads_its_organization(self) -> None:
        """Edit a loaded case and reload without changing organization scope."""
        grid, vm = self.create_grid()
        event = SimpleNamespace(args={"rag_eval_case_id": 12, "org_id": 3})
        case_vm = Mock(rag_eval_case_id=12, org_id=3)
        case_vm.call = AsyncMock()
        dialog = Mock()
        dialog.show = AsyncMock(return_value="save")

        with (
            patch(
                "src.views.rag_evaluation_case_grid.RagEvaluationCaseViewModel",
                return_value=case_vm,
            ),
            patch(
                "src.views.rag_evaluation_case_grid.RagEvaluationCaseDialog",
                return_value=dialog,
            ) as dialog_class,
        ):
            await grid._on_edit(event)

        case_vm.call.assert_awaited_once_with("load", rag_eval_case_id=12, org_id=3)
        dialog_class.assert_called_once_with(case_vm)
        vm.call.assert_awaited_once_with("load", org_id=3)


class RagEvaluationCasePanelTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def create_panel(
        *, org_id: int = 3, selected_id: int = 12
    ) -> tuple[RagEvaluationCasePanel, Mock]:
        """Create a panel shell with a mock list view model."""
        vm = Mock()
        vm.get.side_effect = lambda name, default=None: {
            "org_id": org_id,
            "selected_id": selected_id,
        }.get(name, default)
        vm.call = AsyncMock()
        panel = RagEvaluationCasePanel.__new__(RagEvaluationCasePanel)
        panel.vm = vm
        return panel, vm

    async def test_run_action_dispatches_to_selected_case_view_model(self) -> None:
        """Dispatch the panel run button as an awaited view-model action."""
        panel, vm = self.create_panel()

        await panel._run_selected_case()

        vm.call.assert_awaited_once_with("run")

    async def test_execution_selection_loads_scoped_history(self) -> None:
        """Pass a selected execution ID through to the view model."""
        panel, vm = self.create_panel()

        await panel._on_execution_changed(SimpleNamespace(value="31"))

        vm.call.assert_awaited_once_with(
            "execution_selected",
            rag_eval_execution_id=31,
        )

    async def test_execution_selection_ignores_invalid_values(self) -> None:
        """Ignore malformed history option values without calling the model."""
        panel, vm = self.create_panel()

        await panel._on_execution_changed(SimpleNamespace(value="invalid"))

        vm.call.assert_not_awaited()

    async def test_history_options_keep_the_selected_execution(self) -> None:
        """Update select options while retaining the current execution value."""
        panel, vm = self.create_panel()
        panel.history_select = Mock()
        vm.get.side_effect = lambda name, default=None: {
            "selected_execution_id": 31
        }.get(name, default)
        options = {31: "31 · Completed"}

        await panel._update_history_options(SimpleNamespace(sender=options))

        panel.history_select.set_options.assert_called_once_with(
            options,
            value=31,
        )

    async def test_add_saves_in_the_current_organization_and_reloads(self) -> None:
        """Create a case for the active organization and refresh its rows."""
        panel, vm = self.create_panel(selected_id=0)
        case_vm = Mock(org_id=3)
        dialog = Mock()
        dialog.show = AsyncMock(return_value="save")

        with (
            patch(
                "src.views.rag_evaluation_case_panel.RagEvaluationCaseViewModel",
                return_value=case_vm,
            ) as vm_class,
            patch(
                "src.views.rag_evaluation_case_panel.RagEvaluationCaseDialog",
                return_value=dialog,
            ),
        ):
            await panel._add_case()

        vm_class.assert_called_once_with(org_id=3)
        vm.call.assert_awaited_once_with("load", org_id=3)

    async def test_delete_uses_confirmation_and_preserves_selection_on_failure(
        self,
    ) -> None:
        """Notify on delete errors without clearing the selected case."""
        panel, vm = self.create_panel()
        vm.call.side_effect = RuntimeError("executions reference this case")
        dialog = Mock()
        dialog.show = AsyncMock(return_value="delete")

        with (
            patch(
                "src.views.rag_evaluation_case_panel.DeleteWarningDialog",
                return_value=dialog,
            ),
            patch("src.views.rag_evaluation_case_panel.ui.notify") as notify,
        ):
            await panel._delete_case()

        vm.call.assert_awaited_once_with("delete", rag_eval_case_id=12, org_id=3)
        notify.assert_called_once_with(
            "The evaluation case could not be deleted: executions reference this case",
            type="negative",
        )
        dialog.close.assert_called_once()

    async def test_delete_notifies_when_repository_reports_no_match(self) -> None:
        """Keep the selection and report a no-match deletion result."""
        panel, vm = self.create_panel()
        dialog = Mock()
        dialog.show = AsyncMock(return_value="delete")

        with (
            patch(
                "src.views.rag_evaluation_case_panel.DeleteWarningDialog",
                return_value=dialog,
            ),
            patch("src.views.rag_evaluation_case_panel.ui.notify") as notify,
        ):
            await panel._delete_case()

        notify.assert_called_once_with(
            "The selected evaluation case could not be deleted.",
            type="negative",
        )
        vm.call.assert_awaited_once_with("delete", rag_eval_case_id=12, org_id=3)

    async def test_refresh_reloads_only_the_current_organization(self) -> None:
        """Refresh the current scope and report failures from the list model."""
        panel, vm = self.create_panel(selected_id=0)

        await panel._load_cases()

        vm.call.assert_awaited_once_with("load", org_id=3)
