from typing import Any

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.repositories.postgres.rag_evaluation_case import (
    RagEvaluationCaseRepository,
)


class RagEvaluationCaseModel:
    repo: RagEvaluationCaseRepository = RagEvaluationCaseRepository()

    async def list(self, org_id: int) -> list[RagEvaluationCaseDTO]:
        """List evaluation cases belonging to an organization.

        Args:
            org_id: ID of the organization whose cases should be returned.

        Returns:
            The organization's evaluation cases.
        """
        return await self.repo.list(org_id)

    async def load(
        self, rag_eval_case_id: int, org_id: int
    ) -> RagEvaluationCaseDTO | None:
        """Load an evaluation case owned by an organization.

        Args:
            rag_eval_case_id: ID of the case to load.
            org_id: Organization that must own the case.

        Returns:
            The matching case, or None when it does not exist.
        """
        return await self.repo.load(rag_eval_case_id, org_id)

    async def save(self, case: RagEvaluationCaseDTO) -> dict[str, Any]:
        """Persist an evaluation case.

        Args:
            case: Evaluation case data to save.

        Returns:
            The saved case mapping, including its generated ID when inserted.
        """
        return await self.repo.save(case)

    async def delete(self, rag_eval_case_id: int, org_id: int) -> bool:
        """Delete an evaluation case owned by an organization.

        Args:
            rag_eval_case_id: ID of the case to delete.
            org_id: Organization that must own the case.

        Returns:
            True when the case was deleted, otherwise False.
        """
        return await self.repo.delete(rag_eval_case_id, org_id)
