from typing import Any, LiteralString, cast

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.repositories.postgres.rag_evaluation_base import RagEvaluationRepository


class RagEvaluationCaseRepository(RagEvaluationRepository):
    """PostgreSQL repository for organization-owned RAG evaluation cases."""

    async def list(self, org_id: int) -> list[RagEvaluationCaseDTO]:
        """List cases belonging to an organization.

        Args:
            org_id: Organization whose evaluation cases should be returned.

        Returns:
            Case DTOs ordered by most recently updated first.
        """
        sql: LiteralString = """
            SELECT  rag_eval_case_id, org_id, title, description, user_input,
                    reference, reference_contexts, created_on, created_by,
                    updated_on, updated_by
            FROM    public.rag_evaluation_case
            WHERE   org_id = %s
            ORDER BY updated_on DESC, rag_eval_case_id DESC
        """
        result = await self.execute_query(sql, (org_id,))
        return [
            RagEvaluationCaseDTO.from_dict(cast(dict[str, Any], row)) for row in result
        ]

    async def load(
        self, rag_eval_case_id: int, org_id: int
    ) -> RagEvaluationCaseDTO | None:
        """Load a case only when it belongs to the requested organization.

        Args:
            rag_eval_case_id: Primary key of the case to load.
            org_id: Organization that must own the case.

        Returns:
            The matching case DTO, or None when no owned row exists.
        """
        sql: LiteralString = """
            SELECT  rag_eval_case_id, org_id, title, description, user_input,
                    reference, reference_contexts, created_on, created_by,
                    updated_on, updated_by
            FROM    public.rag_evaluation_case
            WHERE   rag_eval_case_id = %s
                AND org_id = %s
        """
        result = await self.execute_query(sql, (rag_eval_case_id, org_id))
        if result:
            return RagEvaluationCaseDTO.from_dict(cast(dict[str, Any], result[0]))
        return None

    async def save(self, case: RagEvaluationCaseDTO) -> dict[str, Any]:
        """Insert or update a case without changing its owning organization.

        Args:
            case: Case data to persist.

        Returns:
            The case mapping, including its generated ID after insertion.

        Raises:
            ValueError: If an update does not match an organization-owned case.
        """
        insert: LiteralString = """
            INSERT INTO public.rag_evaluation_case (
                org_id, title, description, user_input, reference,
                reference_contexts, created_on, created_by, updated_on, updated_by
            )
            VALUES (
                %(org_id)s, %(title)s, %(description)s, %(user_input)s,
                %(reference)s, %(reference_contexts)s, %(created_on)s,
                %(created_by)s, %(updated_on)s, %(updated_by)s
            )
            RETURNING rag_eval_case_id
        """
        update: LiteralString = """
            UPDATE public.rag_evaluation_case SET
                title = %(title)s,
                description = %(description)s,
                user_input = %(user_input)s,
                reference = %(reference)s,
                reference_contexts = %(reference_contexts)s,
                updated_on = %(updated_on)s,
                updated_by = %(updated_by)s
            WHERE rag_eval_case_id = %(rag_eval_case_id)s
                AND org_id = %(org_id)s
            RETURNING rag_eval_case_id
        """
        return await self._save_checked(
            insert,
            update,
            case.to_dict(),
            key_field="rag_eval_case_id",
            json_fields=("reference_contexts",),
            entity_name="case",
        )

    async def delete(self, rag_eval_case_id: int, org_id: int) -> bool:
        """Delete an organization-owned case.

        Args:
            rag_eval_case_id: Primary key of the case to delete.
            org_id: Organization that must own the case.

        Returns:
            True when a case was deleted, otherwise False.

        Note:
            The database may reject deletion while executions reference the case.
        """
        sql: LiteralString = """
            DELETE FROM public.rag_evaluation_case
            WHERE rag_eval_case_id = %s
                AND org_id = %s
        """
        return await self._delete_scoped(sql, (rag_eval_case_id, org_id))
