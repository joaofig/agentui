import asyncio
import json
from typing import Any

from nicegui import binding
from nicegui.observables import ObservableDict
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.models.rag_evaluation_case import RagEvaluationCaseModel
from src.repositories.postgres.rag_evaluation_execution import (
    RagEvaluationExecutionRepository,
)
from src.repositories.postgres.rag_evaluation_metric import (
    RagEvaluationMetricRepository,
)
from src.services.rag_evaluation import RagEvaluationService
from src.services.user import get_org_id

RagEvaluationCaseRepository = RagEvaluationCaseModel


@binding.bindable_dataclass
class RagEvaluationCaseListViewModel(ViewModel):
    """View model for listing evaluation cases belonging to an organization."""

    def __init__(self) -> None:
        """Initialize the case list and subscribe to reload notifications."""
        super().__init__()
        self.selected_id: int = 0
        self.delete_enabled: bool = False
        self.org_id: int = get_org_id()
        self.cases: GridList = GridList()
        self.repository: RagEvaluationCaseRepository = RagEvaluationCaseRepository()
        self.execution_repository = RagEvaluationExecutionRepository()
        self.metric_repository = RagEvaluationMetricRepository()
        self.evaluation_service = RagEvaluationService()
        self.execution_history: list[RagEvaluationExecutionDTO] = []
        self.execution_options: ObservableDict = ObservableDict(
            {0: "No executions yet"}
        )
        self.selected_execution_id: int = 0
        self.selected_execution: RagEvaluationExecutionDTO | None = None
        self.selected_metrics: list[RagEvaluationMetricDTO] = []
        self.run_busy: bool = False
        self.run_enabled: bool = False
        self.run_progress: str = ""
        self.run_error: str = ""
        self.result_details: str = ""
        self.subscribe(
            channel="rag_evaluation_case_list",
            message="load",
            handler=self._on_load,
        )

    async def load(self, org_id: int | None = None) -> None:
        """Load cases for an organization and replace the observable grid.

        Args:
            org_id: Organization to load; defaults to the current organization.
        """
        organization_id = self.org_id if org_id is None else org_id
        cases = await self.repository.list(org_id=organization_id)
        self.cases.replace([case.to_dict() for case in cases])
        if organization_id != self.org_id:
            self._clear_selection()
            self._clear_execution_state()
        self.org_id = organization_id

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle case-list load, selection, and delete actions.

        Args:
            msg: Action message to handle.
            **kwargs: Optional case ID and organization ID.

        Returns:
            None.
        """
        match msg:
            case "load":
                org_id = int(kwargs.get("org_id", self.org_id))
                await self.load(org_id=org_id)

            case "case_selected":
                if "rag_eval_case_id" in kwargs:
                    organization_id = int(kwargs.get("org_id", self.org_id))
                    current_org_id = get_org_id()
                    if organization_id != current_org_id:
                        self.org_id = current_org_id
                        self._clear_selection()
                        self._clear_execution_state()
                        return None
                    if organization_id != self.org_id:
                        self._clear_selection()
                        self._clear_execution_state()
                    self.selected_id = int(str(kwargs["rag_eval_case_id"]))
                    self.delete_enabled = self.selected_id > 0
                    self.org_id = organization_id
                    self._update_run_enabled()
                    self.run_error = ""
                    if self.selected_id:
                        try:
                            await self.load_execution_history()
                        except Exception:
                            self.run_error = "Execution history could not be loaded."
                    else:
                        self._clear_execution_state()

            case "delete":
                case_id = int(kwargs.get("rag_eval_case_id", self.selected_id) or 0)
                organization_id = int(kwargs.get("org_id", self.org_id) or 0)
                if case_id > 0 and organization_id > 0:
                    deleted = await self.repository.delete(
                        rag_eval_case_id=case_id, org_id=organization_id
                    )
                    if deleted:
                        self._clear_selection()
                        self._clear_execution_state()
                        await self.load(org_id=organization_id)

            case "run":
                await self.run_selected_case()

            case "execution_selected":
                execution_id = int(
                    kwargs.get("rag_eval_execution_id", self.selected_execution_id) or 0
                )
                await self.select_execution(execution_id)
        return None

    async def _on_load(self, **kwargs: Any) -> None:
        """Reload cases after a list notification.

        Args:
            **kwargs: Optional organization ID used to filter the case list.
        """
        organization_id = int(kwargs.get("org_id", self.org_id))
        await self.load(org_id=organization_id)

    def _clear_selection(self) -> None:
        """Reset the selected case and its delete-enabled state."""
        self.selected_id = 0
        self.delete_enabled = False
        self._update_run_enabled()

    async def run_selected_case(self) -> None:
        """Run the selected case once and refresh its persisted history."""
        if self.run_busy:
            return
        if self.selected_id <= 0:
            self.run_error = "Select an evaluation case before running it."
            return

        current_org_id = get_org_id()
        if current_org_id != self.org_id:
            self.run_error = "The selected case is outside the current organization."
            self.run_progress = ""
            return

        case_id = self.selected_id
        self.run_busy = True
        self._update_run_enabled()
        self.run_error = ""
        self.run_progress = "Running direct-RAG retrieval, generation, and scoring…"
        try:
            execution = await self.evaluation_service.run(
                case_id=case_id,
                org_id=current_org_id,
            )
            if self.selected_id == case_id:
                self.run_error = execution.error_message or ""
                self.run_progress = (
                    "Direct-RAG evaluation completed."
                    if execution.status == "completed"
                    else "Direct-RAG evaluation failed."
                )
                await self.load_execution_history(
                    case_id=case_id,
                    selected_execution_id=execution.rag_eval_execution_id,
                )
        except asyncio.CancelledError:
            self.run_progress = "Evaluation cancelled; check its execution history."
            self.run_error = (
                "The run was cancelled; a process interruption may leave it running."
            )
            raise
        except Exception as error:
            self.run_progress = "Direct-RAG evaluation could not be started."
            self.run_error = f"Evaluation error ({type(error).__name__})."
        finally:
            self.run_busy = False
            self._update_run_enabled()

    async def load_execution_history(
        self,
        case_id: int | None = None,
        selected_execution_id: int | None = None,
    ) -> None:
        """Load scoped execution history and select a recent or requested run.

        Args:
            case_id: Case to load; defaults to the current selection.
            selected_execution_id: Execution to select when present in the history.
        """
        target_case_id = self.selected_id if case_id is None else case_id
        current_org_id = get_org_id()
        if target_case_id <= 0 or current_org_id != self.org_id:
            self._clear_execution_state()
            return

        history = await self.execution_repository.list(
            rag_eval_case_id=target_case_id,
            org_id=current_org_id,
        )
        self.execution_history = history
        options = {
            execution.rag_eval_execution_id: self._history_label(execution)
            for execution in history
        }
        if not options:
            options = {0: "No executions yet"}
        self._replace_execution_options(options)

        requested_id = (
            self.selected_execution_id
            if selected_execution_id is None
            else selected_execution_id
        )
        available_ids = {execution.rag_eval_execution_id for execution in history}
        if requested_id not in available_ids:
            requested_id = history[0].rag_eval_execution_id if history else 0
        self.selected_execution_id = requested_id
        await self.select_execution(requested_id, case_id=target_case_id)

    async def select_execution(
        self,
        execution_id: int,
        case_id: int | None = None,
    ) -> None:
        """Load one execution and its metric rows within the current scope.

        Args:
            execution_id: Execution selected in the history control.
            case_id: Owning case; defaults to the current case selection.
        """
        target_case_id = self.selected_id if case_id is None else case_id
        current_org_id = get_org_id()
        if execution_id <= 0:
            self.selected_execution_id = 0
            self.selected_execution = None
            self.selected_metrics = []
            self.result_details = ""
            return
        if target_case_id <= 0 or current_org_id != self.org_id:
            self._clear_execution_state()
            return

        execution = await self.execution_repository.load(
            rag_eval_execution_id=execution_id,
            rag_eval_case_id=target_case_id,
            org_id=current_org_id,
        )
        if execution is None:
            self.selected_execution_id = 0
            self.selected_execution = None
            self.selected_metrics = []
            self.result_details = ""
            self.run_error = (
                "The selected execution is unavailable in this organization."
            )
            return

        metrics = await self.metric_repository.list(
            rag_eval_execution_id=execution_id,
            rag_eval_case_id=target_case_id,
            org_id=current_org_id,
        )
        self.selected_execution_id = execution_id
        self.selected_execution = execution
        self.selected_metrics = metrics
        self.result_details = self._format_execution_details(execution, metrics)

    def _clear_execution_state(self) -> None:
        """Clear the selected execution, metrics, and history selector options."""
        self.execution_history = []
        self._replace_execution_options({0: "No executions yet"})
        self.selected_execution_id = 0
        self.selected_execution = None
        self.selected_metrics = []
        self.run_error = ""
        self.run_progress = ""
        self.result_details = ""

    def _replace_execution_options(self, options: dict[int, str]) -> None:
        """Replace observable selector options with one change notification."""
        dict.clear(self.execution_options)
        self.execution_options.update(options)

    def _update_run_enabled(self) -> None:
        """Enable running only when a case is selected and no run is active."""
        self.run_enabled = self.selected_id > 0 and not self.run_busy

    @staticmethod
    def _history_label(execution: RagEvaluationExecutionDTO) -> str:
        return f"{execution.rag_eval_execution_id} · {execution.status.title()}"

    @staticmethod
    def _format_execution_details(
        execution: RagEvaluationExecutionDTO,
        metrics: list[RagEvaluationMetricDTO],
    ) -> str:
        """Format snapshot evidence and metric outcomes for a plain-text view.

        Args:
            execution: Execution selected from the scoped history.
            metrics: Metric outcomes belonging to that execution.

        Returns:
            A readable direct-RAG result, including reasons but no fake scores.
        """
        lines = [
            "Direct RAG evaluation (not a ChatAgent or web-search evaluation)",
            f"Status: {execution.status}",
            f"Started: {execution.started_on or 'Not started'}",
            f"Finished: {execution.finished_on or 'Not finished'}",
            "",
            "Question:",
            execution.user_input,
            "",
            "Reference answer:",
            execution.reference or "No reference answer provided.",
        ]
        if execution.error_message:
            lines.extend(["", f"Execution error: {execution.error_message}"])
        lines.extend(["", "Answer:", execution.response or "No answer was generated."])
        lines.extend(["", "Retrieved evidence:"])
        contexts = execution.retrieved_contexts or []
        metadata = execution.retrieval_metadata or []
        if not contexts:
            lines.append("No passages were retrieved.")
        for index, context in enumerate(contexts):
            source = metadata[index] if index < len(metadata) else {}
            title = source.get("title") or source.get("file_name") or "Unknown source"
            file_name = source.get("file_name")
            page_ini = source.get("page_ini")
            page_end = source.get("page_end")
            pages = f", pages {page_ini}–{page_end}" if page_ini is not None else ""
            search_type = source.get("search_type")
            score = source.get("score")
            source_details = ", ".join(
                detail
                for detail in (
                    file_name,
                    f"{search_type} search" if search_type else None,
                    f"score {score}" if score is not None else None,
                )
                if detail
            )
            source_details = f" ({source_details})" if source_details else ""
            lines.extend(
                [
                    f"Passage {index + 1} — {title}{pages}{source_details}",
                    context,
                ]
            )
        if execution.reference_contexts is not None:
            lines.extend(["", "Case reference contexts:"])
            lines.extend(execution.reference_contexts or ["No reference contexts."])
        lines.extend(["", "RAGAs metrics:"])
        if not metrics:
            lines.append("No metric outcomes are available.")
        for metric in metrics:
            score = (
                f"score {metric.numeric_value:g}"
                if metric.numeric_value is not None
                else "no score"
            )
            detail = f"{metric.metric_name}: {metric.status}; {score}"
            if metric.error_message:
                detail += f" — {metric.error_message}"
            lines.append(detail)
        lines.extend(
            [
                "",
                "Non-secret configuration:",
                json.dumps(
                    execution.configuration,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                ),
            ]
        )
        if execution.status == "running":
            lines.extend(
                [
                    "",
                    "A process interruption can leave this run in running status; "
                    "there is no automatic recovery.",
                ]
            )
        return "\n".join(lines)
