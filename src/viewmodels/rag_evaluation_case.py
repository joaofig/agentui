from dataclasses import field
from datetime import datetime
from typing import Any

from nicegui import binding
from nicemvvm.tools.user import get_user_name
from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.models.rag_evaluation_case import RagEvaluationCaseModel

RagEvaluationCaseRepository = RagEvaluationCaseModel


@binding.bindable_dataclass
class RagEvaluationCaseViewModel(ViewModel):
    """View model for editing an individual RAG evaluation case."""

    rag_eval_case_id: int = 0
    org_id: int = 1
    title: str = ""
    description: str | None = None
    user_input: str = ""
    reference: str | None = None
    reference_contexts: list[str] | None = None
    created_on: datetime = field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    def __post_init__(self) -> None:
        """Initialize base view-model behavior after dataclass construction."""
        super().__init__()

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle copy, load, and save actions from the case view.

        Args:
            msg: Action message to handle.
            **kwargs: Action data such as a case DTO, case ID, or organization ID.

        Returns:
            None.
        """
        match msg:
            case "copy":
                case = kwargs.get("case")
                if isinstance(case, RagEvaluationCaseDTO):
                    self.copy(case)

            case "load":
                case_id = kwargs.get("rag_eval_case_id", self.rag_eval_case_id)
                org_id = kwargs.get("org_id", self.org_id)
                await self.load(rag_eval_case_id=int(case_id), org_id=int(org_id))

            case "save":
                await self.save()
        return None

    def copy(self, case: RagEvaluationCaseDTO) -> None:
        """Copy all case fields from a DTO into this view model.

        Args:
            case: Source evaluation case DTO.
        """
        self.rag_eval_case_id = case.rag_eval_case_id
        self.org_id = case.org_id
        self.title = case.title
        self.description = case.description
        self.user_input = case.user_input
        self.reference = case.reference
        self.reference_contexts = (
            None if case.reference_contexts is None else list(case.reference_contexts)
        )
        self.created_on = case.created_on
        self.created_by = case.created_by
        self.updated_on = case.updated_on
        self.updated_by = case.updated_by

    def to_dto(self) -> RagEvaluationCaseDTO:
        """Build a case DTO using the current fields and audit metadata.

        Returns:
            A case DTO populated from this view model.
        """
        is_existing = self.rag_eval_case_id > 0
        return RagEvaluationCaseDTO(
            rag_eval_case_id=self.rag_eval_case_id,
            org_id=self.org_id,
            title=self.title,
            description=self.description,
            user_input=self.user_input,
            reference=self.reference,
            reference_contexts=(
                None
                if self.reference_contexts is None
                else list(self.reference_contexts)
            ),
            created_on=(
                self.created_on if is_existing else datetime.now().astimezone()
            ),
            created_by=self.created_by if is_existing else get_user_name(),
            updated_on=datetime.now().astimezone(),
            updated_by=get_user_name(),
        )

    async def load(
        self, rag_eval_case_id: int | None = None, org_id: int | None = None
    ) -> None:
        """Load a case by ID and organization without replacing state on a miss.

        Args:
            rag_eval_case_id: Case ID; defaults to this view model's current ID.
            org_id: Owning organization; defaults to this view model's organization.
        """
        case_id = (
            self.rag_eval_case_id if rag_eval_case_id is None else rag_eval_case_id
        )
        organization_id = self.org_id if org_id is None else org_id
        if case_id <= 0:
            return

        repository = RagEvaluationCaseRepository()
        case = await repository.load(rag_eval_case_id=case_id, org_id=organization_id)
        if case is not None:
            self.copy(case)

    async def save(self) -> None:
        """Persist this case and apply its generated ID when inserted."""
        case = self.to_dto()
        repository = RagEvaluationCaseRepository()
        result = await repository.save(case)
        case_id = result.get("rag_eval_case_id")
        if isinstance(case_id, int) and case_id > 0:
            case.rag_eval_case_id = case_id
        self.copy(case)
