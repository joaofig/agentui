import asyncio
import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.viewmodels.rag_evaluation_case import RagEvaluationCaseViewModel
from src.viewmodels.rag_evaluation_case_list import RagEvaluationCaseListViewModel


class RagEvaluationCaseViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_case(self, case_id: int = 0) -> RagEvaluationCaseDTO:
        """Create a representative case DTO for view-model tests.

        Args:
            case_id: ID to assign to the case.

        Returns:
            A populated evaluation case DTO.
        """
        return RagEvaluationCaseDTO(
            rag_eval_case_id=case_id,
            org_id=3,
            title="A case",
            description="Case description",
            user_input="What is the answer?",
            reference="The expected answer.",
            reference_contexts=["First passage", "Second passage"],
            created_on=datetime(2026, 11, 21, 14, 50, tzinfo=UTC),
            created_by="creator",
            updated_on=datetime(2026, 11, 22, 14, 50, tzinfo=UTC),
            updated_by="editor",
        )

    def test_copy_and_to_dto_preserve_fields_and_copy_context_list(self) -> None:
        """Preserve nullable and scalar fields without sharing the contexts list."""
        case = self.make_case(case_id=12)
        view_model = RagEvaluationCaseViewModel()

        view_model.copy(case)

        self.assertEqual(view_model.rag_eval_case_id, case.rag_eval_case_id)
        self.assertEqual(view_model.org_id, case.org_id)
        self.assertEqual(view_model.title, case.title)
        self.assertEqual(view_model.description, case.description)
        self.assertEqual(view_model.user_input, case.user_input)
        self.assertEqual(view_model.reference, case.reference)
        self.assertEqual(view_model.reference_contexts, case.reference_contexts)
        self.assertIsNot(view_model.reference_contexts, case.reference_contexts)
        self.assertEqual(view_model.created_on, case.created_on)
        self.assertEqual(view_model.created_by, case.created_by)
        self.assertEqual(view_model.updated_on, case.updated_on)
        self.assertEqual(view_model.updated_by, case.updated_by)

        converted = view_model.to_dto()
        self.assertEqual(converted.rag_eval_case_id, case.rag_eval_case_id)
        self.assertEqual(converted.org_id, case.org_id)
        self.assertEqual(converted.title, case.title)
        self.assertEqual(converted.description, case.description)
        self.assertEqual(converted.user_input, case.user_input)
        self.assertEqual(converted.reference, case.reference)
        self.assertEqual(converted.reference_contexts, case.reference_contexts)
        self.assertEqual(converted.created_on, case.created_on)
        self.assertEqual(converted.created_by, case.created_by)
        self.assertIsNot(converted.reference_contexts, view_model.reference_contexts)

    def test_copy_and_to_dto_preserve_nullable_and_empty_values(self) -> None:
        """Keep null contexts distinct from an explicitly empty context list."""
        for contexts in (None, []):
            with self.subTest(contexts=contexts):
                case = self.make_case(case_id=12)
                case.description = None
                case.reference = None
                case.reference_contexts = contexts
                view_model = RagEvaluationCaseViewModel()

                view_model.copy(case)
                converted = view_model.to_dto()

                self.assertIsNone(view_model.description)
                self.assertIsNone(view_model.reference)
                self.assertEqual(view_model.reference_contexts, contexts)
                self.assertEqual(converted.reference_contexts, contexts)
                if contexts is not None:
                    self.assertIsNot(converted.reference_contexts, contexts)

    def test_to_dto_sets_creation_and_update_audit_fields_for_new_case(self) -> None:
        """Populate creation and update metadata for a newly created case."""
        created_on = datetime(2026, 11, 23, 14, 50, tzinfo=UTC)
        updated_on = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = RagEvaluationCaseViewModel(org_id=3, title="A case")

        with (
            patch("src.viewmodels.rag_evaluation_case.datetime") as mock_datetime,
            patch(
                "src.viewmodels.rag_evaluation_case.get_user_name",
                side_effect=["creator", "editor"],
            ),
        ):
            mock_datetime.now.side_effect = [created_on, updated_on]
            converted = view_model.to_dto()

        self.assertEqual(converted.created_on, created_on)
        self.assertEqual(converted.created_by, "creator")
        self.assertEqual(converted.updated_on, updated_on)
        self.assertEqual(converted.updated_by, "editor")

    def test_to_dto_preserves_creation_audit_fields_for_existing_case(self) -> None:
        """Preserve creation metadata while refreshing update metadata."""
        case = self.make_case(case_id=12)
        updated_on = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = RagEvaluationCaseViewModel()
        view_model.copy(case)

        with (
            patch("src.viewmodels.rag_evaluation_case.datetime") as mock_datetime,
            patch(
                "src.viewmodels.rag_evaluation_case.get_user_name",
                return_value="editor",
            ),
        ):
            mock_datetime.now.return_value = updated_on
            converted = view_model.to_dto()

        self.assertEqual(converted.created_on, case.created_on)
        self.assertEqual(converted.created_by, case.created_by)
        self.assertEqual(converted.updated_on, updated_on)
        self.assertEqual(converted.updated_by, "editor")

    async def test_save_applies_generated_id_and_updates_view_model(self) -> None:
        """Persist a case and retain the generated ID in the view model."""
        repository = AsyncMock()
        repository.save.return_value = {"rag_eval_case_id": 12}
        view_model = RagEvaluationCaseViewModel(
            org_id=3,
            title="A case",
            user_input="What is the answer?",
            reference_contexts=["passage"],
        )

        with patch(
            "src.viewmodels.rag_evaluation_case.RagEvaluationCaseRepository",
            return_value=repository,
        ):
            await view_model.save()

        repository.save.assert_awaited_once()
        saved_case = repository.save.await_args.args[0]
        self.assertEqual(saved_case.org_id, 3)
        self.assertEqual(saved_case.title, "A case")
        self.assertEqual(view_model.rag_eval_case_id, 12)
        self.assertEqual(view_model.reference_contexts, ["passage"])

    async def test_save_preserves_current_id_when_repository_result_has_no_id(
        self,
    ) -> None:
        """Do not clear an existing case ID when a result omits the key."""
        repository = AsyncMock()
        repository.save.return_value = {}
        view_model = RagEvaluationCaseViewModel(rag_eval_case_id=7)

        with patch(
            "src.viewmodels.rag_evaluation_case.RagEvaluationCaseRepository",
            return_value=repository,
        ):
            await view_model.save()

        self.assertEqual(view_model.rag_eval_case_id, 7)

    async def test_save_propagates_repository_error(self) -> None:
        """Propagate persistence failures to the caller."""
        repository = AsyncMock()
        repository.save.side_effect = RuntimeError("save failed")
        view_model = RagEvaluationCaseViewModel(title="A case")

        with (
            patch(
                "src.viewmodels.rag_evaluation_case.RagEvaluationCaseRepository",
                return_value=repository,
            ),
            self.assertRaisesRegex(RuntimeError, "save failed"),
        ):
            await view_model.save()

    async def test_load_uses_case_and_organization_and_copies_result(self) -> None:
        """Load a case through the organization-scoped repository method."""
        repository = AsyncMock()
        case = self.make_case(case_id=12)
        repository.load.return_value = case
        view_model = RagEvaluationCaseViewModel()

        with patch(
            "src.viewmodels.rag_evaluation_case.RagEvaluationCaseRepository",
            return_value=repository,
        ):
            await view_model.load(rag_eval_case_id=12, org_id=3)

        repository.load.assert_awaited_once_with(rag_eval_case_id=12, org_id=3)
        self.assertEqual(view_model.rag_eval_case_id, 12)
        self.assertEqual(view_model.title, "A case")

    async def test_missing_case_does_not_replace_view_model_state(self) -> None:
        """Leave the current case unchanged when a scoped lookup misses."""
        repository = AsyncMock()
        repository.load.return_value = None
        view_model = RagEvaluationCaseViewModel()
        view_model.copy(self.make_case(case_id=12))

        with patch(
            "src.viewmodels.rag_evaluation_case.RagEvaluationCaseRepository",
            return_value=repository,
        ):
            await view_model.load(rag_eval_case_id=55, org_id=9)

        repository.load.assert_awaited_once_with(rag_eval_case_id=55, org_id=9)
        self.assertEqual(view_model.rag_eval_case_id, 12)
        self.assertEqual(view_model.org_id, 3)
        self.assertEqual(view_model.title, "A case")

    async def test_new_case_load_does_not_query_repository(self) -> None:
        """Skip repository access when no case ID is available."""
        view_model = RagEvaluationCaseViewModel()

        with patch(
            "src.viewmodels.rag_evaluation_case.RagEvaluationCaseRepository"
        ) as repository:
            await view_model.load()

        repository.assert_not_called()

    async def test_call_dispatches_copy_save_and_load_actions(self) -> None:
        """Dispatch view actions to the corresponding view-model methods."""
        view_model = RagEvaluationCaseViewModel()
        case = self.make_case(case_id=12)
        view_model.save = AsyncMock()
        view_model.load = AsyncMock()

        await view_model._on_call("copy", case=case)
        await view_model._on_call("save")
        await view_model._on_call("load", rag_eval_case_id=12, org_id=3)

        self.assertEqual(view_model.rag_eval_case_id, 12)
        view_model.save.assert_awaited_once_with()
        view_model.load.assert_awaited_once_with(rag_eval_case_id=12, org_id=3)


class RagEvaluationCaseListViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_case(self, case_id: int = 12) -> RagEvaluationCaseDTO:
        """Create a representative case DTO for list tests.

        Args:
            case_id: ID to assign to the case.

        Returns:
            A populated evaluation case DTO.
        """
        return RagEvaluationCaseDTO(
            rag_eval_case_id=case_id,
            org_id=3,
            title="A case",
            user_input="What is the answer?",
        )

    def make_view_model(
        self,
    ) -> tuple[RagEvaluationCaseListViewModel, MagicMock, AsyncMock]:
        """Build a case-list view model with mocked grid and repository.

        Returns:
            The view model, grid mock, and repository mock.
        """
        cases = MagicMock()
        repository = AsyncMock()
        execution_repository = AsyncMock()
        metric_repository = AsyncMock()
        evaluation_service = AsyncMock()
        with (
            patch(
                "src.viewmodels.rag_evaluation_case_list.GridList", return_value=cases
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationCaseRepository",
                return_value=repository,
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationExecutionRepository",
                return_value=execution_repository,
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationMetricRepository",
                return_value=metric_repository,
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationService",
                return_value=evaluation_service,
            ),
            patch.object(RagEvaluationCaseListViewModel, "subscribe"),
        ):
            view_model = RagEvaluationCaseListViewModel()
        return view_model, cases, repository

    def make_execution(
        self,
        execution_id: int,
        *,
        status: str = "completed",
        response: str | None = "An answer.",
        error_message: str | None = None,
    ) -> RagEvaluationExecutionDTO:
        """Create a representative execution snapshot for list tests."""
        return RagEvaluationExecutionDTO(
            rag_eval_execution_id=execution_id,
            rag_eval_case_id=12,
            user_input="What is the answer?",
            response=response,
            retrieved_contexts=["A retrieved passage."],
            status=status,
            error_message=error_message,
        )

    async def test_case_selection_loads_latest_scoped_execution_and_metrics(
        self,
    ) -> None:
        """Select the newest execution and load its metrics within the case scope."""
        view_model, _, _ = self.make_view_model()
        older = self.make_execution(20, status="running", response=None)
        latest = self.make_execution(21)
        view_model.execution_repository.list.return_value = [latest, older]
        view_model.execution_repository.load.return_value = latest
        metric = RagEvaluationMetricDTO(
            rag_eval_execution_id=21,
            metric_name="faithfulness",
            status="skipped",
            error_message="Skipped because retrieved contexts are unavailable.",
        )
        view_model.metric_repository.list.return_value = [metric]

        with patch(
            "src.viewmodels.rag_evaluation_case_list.get_org_id", return_value=3
        ):
            await view_model._on_call("case_selected", rag_eval_case_id="12", org_id=3)

        view_model.execution_repository.list.assert_awaited_once_with(
            rag_eval_case_id=12, org_id=3
        )
        view_model.execution_repository.load.assert_awaited_once_with(
            rag_eval_execution_id=21,
            rag_eval_case_id=12,
            org_id=3,
        )
        view_model.metric_repository.list.assert_awaited_once_with(
            rag_eval_execution_id=21,
            rag_eval_case_id=12,
            org_id=3,
        )
        self.assertEqual(view_model.selected_execution_id, 21)
        self.assertEqual(view_model.selected_execution, latest)
        self.assertEqual(view_model.selected_metrics, [metric])
        self.assertEqual(view_model.execution_options[21], "21 · Completed")
        self.assertIn("Direct RAG", view_model.result_details)
        self.assertIn("Skipped because retrieved contexts", view_model.result_details)

    async def test_run_disables_duplicates_and_refreshes_execution_history(
        self,
    ) -> None:
        """Disable a second run while busy and select the completed execution."""
        view_model, _, _ = self.make_view_model()
        view_model.selected_id = 12
        view_model.org_id = 3
        view_model.run_enabled = True
        result = self.make_execution(31)
        started = asyncio.Event()
        resume = asyncio.Event()

        async def run_evaluation(
            case_id: int, org_id: int
        ) -> RagEvaluationExecutionDTO:
            started.set()
            await resume.wait()
            return result

        view_model.evaluation_service.run.side_effect = run_evaluation
        view_model.execution_repository.list.return_value = [result]
        view_model.execution_repository.load.return_value = result
        view_model.metric_repository.list.return_value = []
        with patch(
            "src.viewmodels.rag_evaluation_case_list.get_org_id", return_value=3
        ):
            task = asyncio.create_task(view_model._on_call("run"))
            await started.wait()
            self.assertTrue(view_model.run_busy)
            self.assertFalse(view_model.run_enabled)
            await view_model._on_call("run")
            view_model.evaluation_service.run.assert_awaited_once_with(
                case_id=12, org_id=3
            )
            resume.set()
            await task

        self.assertFalse(view_model.run_busy)
        self.assertTrue(view_model.run_enabled)
        self.assertEqual(view_model.selected_execution_id, 31)
        self.assertEqual(view_model.run_progress, "Direct-RAG evaluation completed.")
        self.assertIn("An answer.", view_model.result_details)

    async def test_failed_run_exposes_metric_reasons_without_placeholder_scores(
        self,
    ) -> None:
        """Show failed and skipped metric explanations, never a fake zero score."""
        view_model, _, _ = self.make_view_model()
        view_model.selected_id = 12
        view_model.org_id = 3
        result = self.make_execution(
            32,
            status="failed",
            error_message="RAGAs metrics failed: faithfulness: judge error",
        )
        view_model.evaluation_service.run.return_value = result
        view_model.execution_repository.list.return_value = [result]
        view_model.execution_repository.load.return_value = result
        view_model.metric_repository.list.return_value = [
            RagEvaluationMetricDTO(
                rag_eval_execution_id=32,
                metric_name="faithfulness",
                status="failed",
                error_message="judge error",
            ),
            RagEvaluationMetricDTO(
                rag_eval_execution_id=32,
                metric_name="context_recall",
                status="skipped",
                error_message="Skipped because reference answer is unavailable.",
            ),
        ]

        with patch(
            "src.viewmodels.rag_evaluation_case_list.get_org_id", return_value=3
        ):
            await view_model._on_call("run")

        self.assertIn("judge error", view_model.run_error)
        self.assertIn("faithfulness: failed", view_model.result_details)
        self.assertIn("context_recall: skipped", view_model.result_details)
        self.assertIn("reference answer is unavailable", view_model.result_details)
        self.assertNotIn("score: 0", view_model.result_details)

    async def test_run_rejects_case_from_a_different_current_organization(self) -> None:
        """Avoid starting a run if the selected case is outside app context."""
        view_model, _, _ = self.make_view_model()
        view_model.selected_id = 12
        view_model.org_id = 3

        with patch(
            "src.viewmodels.rag_evaluation_case_list.get_org_id", return_value=4
        ):
            await view_model._on_call("run")

        view_model.evaluation_service.run.assert_not_awaited()
        self.assertIn("current organization", view_model.run_error)

    async def test_initialization_creates_grid_repository_and_subscription(
        self,
    ) -> None:
        """Initialize case-list state and subscribe to reload notifications."""
        cases = MagicMock()
        repository = AsyncMock()
        execution_repository = AsyncMock()
        metric_repository = AsyncMock()
        evaluation_service = AsyncMock()

        with (
            patch(
                "src.viewmodels.rag_evaluation_case_list.GridList", return_value=cases
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationCaseRepository",
                return_value=repository,
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationExecutionRepository",
                return_value=execution_repository,
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationMetricRepository",
                return_value=metric_repository,
            ),
            patch(
                "src.viewmodels.rag_evaluation_case_list.RagEvaluationService",
                return_value=evaluation_service,
            ),
            patch.object(RagEvaluationCaseListViewModel, "subscribe") as subscribe,
        ):
            view_model = RagEvaluationCaseListViewModel()

        self.assertIs(view_model.cases, cases)
        self.assertIs(view_model.repository, repository)
        self.assertIs(view_model.execution_repository, execution_repository)
        self.assertIs(view_model.metric_repository, metric_repository)
        self.assertIs(view_model.evaluation_service, evaluation_service)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)
        subscribe.assert_called_once_with(
            channel="rag_evaluation_case_list",
            message="load",
            handler=view_model._on_load,
        )

    async def test_load_replaces_cases_with_organization_results(self) -> None:
        """Convert repository results into dictionaries for the grid."""
        view_model, cases, repository = self.make_view_model()
        evaluation_cases = [self.make_case(12), self.make_case(13)]
        repository.list.return_value = evaluation_cases

        await view_model.load(org_id=3)

        repository.list.assert_awaited_once_with(org_id=3)
        cases.replace.assert_called_once_with(
            [case.to_dict() for case in evaluation_cases]
        )
        self.assertEqual(view_model.org_id, 3)

    async def test_load_for_new_organization_clears_previous_selection(self) -> None:
        """Clear selection when changing the organization being displayed."""
        view_model, _, repository = self.make_view_model()
        view_model.org_id = 3
        view_model.selected_id = 12
        view_model.delete_enabled = True
        repository.list.return_value = []

        await view_model.load(org_id=4)

        self.assertEqual(view_model.org_id, 4)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_failed_load_preserves_existing_grid_and_selection(self) -> None:
        """Propagate list failures without changing list or selection state."""
        view_model, cases, repository = self.make_view_model()
        repository.list.side_effect = RuntimeError("list failed")
        view_model.org_id = 3
        view_model.selected_id = 12
        view_model.delete_enabled = True

        with self.assertRaisesRegex(RuntimeError, "list failed"):
            await view_model.load(org_id=4)

        cases.replace.assert_not_called()
        self.assertEqual(view_model.org_id, 3)
        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

    async def test_load_action_and_notification_call_load(self) -> None:
        """Handle explicit load actions and subscribed notifications."""
        view_model, cases, repository = self.make_view_model()
        repository.list.return_value = []

        await view_model._on_call("load", org_id=3)
        await view_model._on_load(org_id=3)

        self.assertEqual(
            repository.list.await_args_list, [call(org_id=3), call(org_id=3)]
        )
        self.assertEqual(cases.replace.call_args_list, [call([]), call([])])

    async def test_selection_updates_id_delete_state_and_organization(self) -> None:
        """Select a case and reset the previous organization’s selection."""
        view_model, _, _ = self.make_view_model()
        view_model.org_id = 3
        view_model.selected_id = 7
        view_model.delete_enabled = True

        with patch(
            "src.viewmodels.rag_evaluation_case_list.get_org_id", return_value=4
        ):
            await view_model._on_call("case_selected", rag_eval_case_id="12", org_id=4)

        self.assertEqual(view_model.org_id, 4)
        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

        with patch(
            "src.viewmodels.rag_evaluation_case_list.get_org_id", return_value=4
        ):
            await view_model._on_call("case_selected", rag_eval_case_id="0")
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_selection_without_case_id_does_not_change_state(self) -> None:
        """Ignore incomplete selection actions."""
        view_model, _, _ = self.make_view_model()
        view_model.selected_id = 12
        view_model.delete_enabled = True

        await view_model._on_call("case_selected")

        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

    async def test_delete_uses_selection_and_reloads_after_success(self) -> None:
        """Delete an owned case and refresh the same organization's list."""
        view_model, cases, repository = self.make_view_model()
        view_model.org_id = 3
        view_model.selected_id = 12
        view_model.delete_enabled = True
        repository.delete.return_value = True
        repository.list.return_value = [self.make_case(13)]

        result = await view_model._on_call("delete")

        self.assertIsNone(result)
        self.assertEqual(
            repository.method_calls,
            [
                call.delete(rag_eval_case_id=12, org_id=3),
                call.list(org_id=3),
            ],
        )
        cases.replace.assert_called_once()
        self.assertEqual(cases.replace.call_args.args[0][0]["rag_eval_case_id"], 13)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_delete_uses_explicit_id_and_does_not_reload_on_no_match(
        self,
    ) -> None:
        """Do not reload or clear state when scoped deletion finds no case."""
        view_model, cases, repository = self.make_view_model()
        view_model.selected_id = 99
        view_model.delete_enabled = True
        repository.delete.return_value = False

        await view_model._on_call("delete", rag_eval_case_id=12, org_id=3)

        repository.delete.assert_awaited_once_with(rag_eval_case_id=12, org_id=3)
        repository.list.assert_not_awaited()
        cases.replace.assert_not_called()
        self.assertEqual(view_model.selected_id, 99)
        self.assertTrue(view_model.delete_enabled)

    async def test_delete_failure_propagates_without_reload_or_selection_reset(
        self,
    ) -> None:
        """Propagate database errors and preserve the current selected case."""
        view_model, cases, repository = self.make_view_model()
        repository.delete.side_effect = RuntimeError("delete failed")
        view_model.selected_id = 12
        view_model.delete_enabled = True

        with self.assertRaisesRegex(RuntimeError, "delete failed"):
            await view_model._on_call("delete")

        repository.list.assert_not_awaited()
        cases.replace.assert_not_called()
        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

    async def test_delete_without_valid_case_or_organization_is_ignored(self) -> None:
        """Ignore deletion when its case or organization ID is invalid."""
        cases_to_test = (
            ({}, 0),
            ({"rag_eval_case_id": 0}, 12),
            ({"org_id": 0}, 12),
        )
        for kwargs, selected_id in cases_to_test:
            with self.subTest(kwargs=kwargs, selected_id=selected_id):
                view_model, cases, repository = self.make_view_model()
                view_model.selected_id = selected_id
                view_model.delete_enabled = selected_id > 0

                await view_model._on_call("delete", **kwargs)

                repository.delete.assert_not_awaited()
                repository.list.assert_not_awaited()
                cases.replace.assert_not_called()
                self.assertEqual(view_model.selected_id, selected_id)
                self.assertEqual(view_model.delete_enabled, selected_id > 0)


if __name__ == "__main__":
    unittest.main()
