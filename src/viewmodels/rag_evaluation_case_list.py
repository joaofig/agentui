from typing import Any

from nicegui import binding
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.models.rag_evaluation_case import RagEvaluationCaseModel

RagEvaluationCaseRepository = RagEvaluationCaseModel


@binding.bindable_dataclass
class RagEvaluationCaseListViewModel(ViewModel):
    """View model for listing evaluation cases belonging to an organization."""

    def __init__(self) -> None:
        """Initialize the case list and subscribe to reload notifications."""
        super().__init__()
        self.selected_id: int = 0
        self.delete_enabled: bool = False
        self.org_id: int = 1
        self.cases: GridList = GridList()
        self.repository: RagEvaluationCaseRepository = RagEvaluationCaseRepository()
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
                    if organization_id != self.org_id:
                        self._clear_selection()
                    self.selected_id = int(str(kwargs["rag_eval_case_id"]))
                    self.delete_enabled = self.selected_id > 0
                    self.org_id = organization_id

            case "delete":
                case_id = int(kwargs.get("rag_eval_case_id", self.selected_id) or 0)
                organization_id = int(kwargs.get("org_id", self.org_id) or 0)
                if case_id > 0 and organization_id > 0:
                    deleted = await self.repository.delete(
                        rag_eval_case_id=case_id, org_id=organization_id
                    )
                    if deleted:
                        self._clear_selection()
                        await self.load(org_id=organization_id)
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
