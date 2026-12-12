from typing import Any, LiteralString, cast

from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.repositories.postgres.rag_evaluation_base import RagEvaluationRepository


class RagEvaluationExecutionRepository(RagEvaluationRepository):
    """PostgreSQL repository for executions owned by evaluation cases."""

    async def list(
        self, rag_eval_case_id: int, org_id: int
    ) -> list[RagEvaluationExecutionDTO]:
        """List executions for a case owned by the requested organization.

        Args:
            rag_eval_case_id: Case whose executions should be returned.
            org_id: Organization that must own the case.

        Returns:
            Execution DTOs ordered by creation time, newest first.
        """
        sql: LiteralString = """
            SELECT  execution.rag_eval_execution_id, execution.rag_eval_case_id,
                    execution.user_input, execution.reference,
                    execution.reference_contexts, execution.response,
                    execution.retrieved_contexts, execution.retrieval_metadata,
                    execution.configuration, execution.status,
                    execution.error_message, execution.started_on,
                    execution.finished_on, execution.created_on,
                    execution.created_by, execution.updated_on, execution.updated_by
            FROM    public.rag_evaluation_execution AS execution
            JOIN    public.rag_evaluation_case AS evaluation_case
                ON evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
            WHERE   execution.rag_eval_case_id = %s
                AND evaluation_case.org_id = %s
            ORDER BY execution.created_on DESC, execution.rag_eval_execution_id DESC
        """
        result = await self.execute_query(sql, (rag_eval_case_id, org_id))
        return [
            RagEvaluationExecutionDTO.from_dict(cast(dict[str, Any], row))
            for row in result
        ]

    async def load(
        self, rag_eval_execution_id: int, rag_eval_case_id: int, org_id: int
    ) -> RagEvaluationExecutionDTO | None:
        """Load an execution through its case and organization ownership chain.

        Args:
            rag_eval_execution_id: Primary key of the execution to load.
            rag_eval_case_id: Case that must own the execution.
            org_id: Organization that must own the case.

        Returns:
            The matching execution DTO, or None when no owned row exists.
        """
        sql: LiteralString = """
            SELECT  execution.rag_eval_execution_id, execution.rag_eval_case_id,
                    execution.user_input, execution.reference,
                    execution.reference_contexts, execution.response,
                    execution.retrieved_contexts, execution.retrieval_metadata,
                    execution.configuration, execution.status,
                    execution.error_message, execution.started_on,
                    execution.finished_on, execution.created_on,
                    execution.created_by, execution.updated_on, execution.updated_by
            FROM    public.rag_evaluation_execution AS execution
            JOIN    public.rag_evaluation_case AS evaluation_case
                ON evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
            WHERE   execution.rag_eval_execution_id = %s
                AND execution.rag_eval_case_id = %s
                AND evaluation_case.org_id = %s
        """
        result = await self.execute_query(
            sql, (rag_eval_execution_id, rag_eval_case_id, org_id)
        )
        if result:
            return RagEvaluationExecutionDTO.from_dict(cast(dict[str, Any], result[0]))
        return None

    async def save(
        self, execution: RagEvaluationExecutionDTO, org_id: int
    ) -> dict[str, Any]:
        """Insert or update an execution under its existing case.

        Args:
            execution: Execution data to persist.
            org_id: Organization that must own the execution's case.

        Returns:
            The execution mapping, including its generated ID after insertion.

        Raises:
            ValueError: If the case or execution is outside the requested scope.
        """
        insert: LiteralString = """
            INSERT INTO public.rag_evaluation_execution (
                rag_eval_case_id, user_input, reference, reference_contexts,
                response, retrieved_contexts, retrieval_metadata, configuration,
                status, error_message, started_on, finished_on, created_on,
                created_by, updated_on, updated_by
            )
            SELECT %(rag_eval_case_id)s, %(user_input)s, %(reference)s,
                %(reference_contexts)s, %(response)s, %(retrieved_contexts)s,
                %(retrieval_metadata)s, %(configuration)s, %(status)s,
                %(error_message)s, %(started_on)s, %(finished_on)s, %(created_on)s,
                %(created_by)s, %(updated_on)s, %(updated_by)s
            WHERE EXISTS (
                SELECT 1
                FROM public.rag_evaluation_case AS evaluation_case
                WHERE evaluation_case.rag_eval_case_id = %(rag_eval_case_id)s
                    AND evaluation_case.org_id = %(org_id)s
            )
            RETURNING rag_eval_execution_id
        """
        update: LiteralString = """
            UPDATE public.rag_evaluation_execution AS execution SET
                user_input = %(user_input)s,
                reference = %(reference)s,
                reference_contexts = %(reference_contexts)s,
                response = %(response)s,
                retrieved_contexts = %(retrieved_contexts)s,
                retrieval_metadata = %(retrieval_metadata)s,
                configuration = %(configuration)s,
                status = %(status)s,
                error_message = %(error_message)s,
                started_on = %(started_on)s,
                finished_on = %(finished_on)s,
                updated_on = %(updated_on)s,
                updated_by = %(updated_by)s
            WHERE execution.rag_eval_execution_id = %(rag_eval_execution_id)s
                AND execution.rag_eval_case_id = %(rag_eval_case_id)s
                AND EXISTS (
                    SELECT 1
                    FROM public.rag_evaluation_case AS evaluation_case
                    WHERE evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
                        AND evaluation_case.org_id = %(org_id)s
                )
            RETURNING rag_eval_execution_id
        """
        return await self._save_checked(
            insert,
            update,
            execution.to_dict(),
            key_field="rag_eval_execution_id",
            json_fields=(
                "reference_contexts",
                "retrieved_contexts",
                "retrieval_metadata",
                "configuration",
            ),
            entity_name="execution",
            extra_params={"org_id": org_id},
        )

    async def delete(
        self, rag_eval_execution_id: int, rag_eval_case_id: int, org_id: int
    ) -> bool:
        """Delete an execution through its organization-owned case.

        Args:
            rag_eval_execution_id: Primary key of the execution to delete.
            rag_eval_case_id: Case that must own the execution.
            org_id: Organization that must own the case.

        Returns:
            True when an execution was deleted, otherwise False.
        """
        sql: LiteralString = """
            DELETE FROM public.rag_evaluation_execution AS execution
            USING public.rag_evaluation_case AS evaluation_case
            WHERE execution.rag_eval_execution_id = %s
                AND execution.rag_eval_case_id = %s
                AND evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
                AND evaluation_case.org_id = %s
        """
        return await self._delete_scoped(
            sql, (rag_eval_execution_id, rag_eval_case_id, org_id)
        )
