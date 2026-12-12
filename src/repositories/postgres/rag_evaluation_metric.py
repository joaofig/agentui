from typing import Any, LiteralString, cast

from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.repositories.postgres.rag_evaluation_base import RagEvaluationRepository


class RagEvaluationMetricRepository(RagEvaluationRepository):
    """PostgreSQL repository for metrics owned by evaluation executions."""

    async def list(
        self, rag_eval_execution_id: int, rag_eval_case_id: int, org_id: int
    ) -> list[RagEvaluationMetricDTO]:
        """List metrics through their execution, case, and organization.

        Args:
            rag_eval_execution_id: Execution whose metrics should be returned.
            rag_eval_case_id: Case that must own the execution.
            org_id: Organization that must own the case.

        Returns:
            Metric DTOs ordered by name.
        """
        sql: LiteralString = """
            SELECT  metric.rag_eval_metric_id, metric.rag_eval_execution_id,
                    metric.metric_name, metric.status, metric.numeric_value,
                    metric.text_value, metric.details, metric.error_message,
                    metric.created_on, metric.created_by
            FROM    public.rag_evaluation_metric AS metric
            JOIN    public.rag_evaluation_execution AS execution
                ON execution.rag_eval_execution_id = metric.rag_eval_execution_id
            JOIN    public.rag_evaluation_case AS evaluation_case
                ON evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
            WHERE   metric.rag_eval_execution_id = %s
                AND execution.rag_eval_case_id = %s
                AND evaluation_case.org_id = %s
            ORDER BY metric.metric_name, metric.rag_eval_metric_id
        """
        result = await self.execute_query(
            sql, (rag_eval_execution_id, rag_eval_case_id, org_id)
        )
        return [
            RagEvaluationMetricDTO.from_dict(cast(dict[str, Any], row))
            for row in result
        ]

    async def load(
        self,
        rag_eval_metric_id: int,
        rag_eval_execution_id: int,
        rag_eval_case_id: int,
        org_id: int,
    ) -> RagEvaluationMetricDTO | None:
        """Load a metric through its full ownership chain.

        Args:
            rag_eval_metric_id: Primary key of the metric to load.
            rag_eval_execution_id: Execution that must own the metric.
            rag_eval_case_id: Case that must own the execution.
            org_id: Organization that must own the case.

        Returns:
            The matching metric DTO, or None when no owned row exists.
        """
        sql: LiteralString = """
            SELECT  metric.rag_eval_metric_id, metric.rag_eval_execution_id,
                    metric.metric_name, metric.status, metric.numeric_value,
                    metric.text_value, metric.details, metric.error_message,
                    metric.created_on, metric.created_by
            FROM    public.rag_evaluation_metric AS metric
            JOIN    public.rag_evaluation_execution AS execution
                ON execution.rag_eval_execution_id = metric.rag_eval_execution_id
            JOIN    public.rag_evaluation_case AS evaluation_case
                ON evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
            WHERE   metric.rag_eval_metric_id = %s
                AND metric.rag_eval_execution_id = %s
                AND execution.rag_eval_case_id = %s
                AND evaluation_case.org_id = %s
        """
        result = await self.execute_query(
            sql,
            (rag_eval_metric_id, rag_eval_execution_id, rag_eval_case_id, org_id),
        )
        if result:
            return RagEvaluationMetricDTO.from_dict(cast(dict[str, Any], result[0]))
        return None

    async def save(
        self, metric: RagEvaluationMetricDTO, rag_eval_case_id: int, org_id: int
    ) -> dict[str, Any]:
        """Insert or update a metric under its existing execution and case.

        Args:
            metric: Metric data to persist.
            rag_eval_case_id: Case that must own the metric's execution.
            org_id: Organization that must own the case.

        Returns:
            The metric mapping, including its generated ID after insertion.

        Raises:
            ValueError: If the execution or metric is outside the requested scope.
        """
        insert: LiteralString = """
            INSERT INTO public.rag_evaluation_metric (
                rag_eval_execution_id, metric_name, status, numeric_value,
                text_value, details, error_message, created_on, created_by
            )
            SELECT %(rag_eval_execution_id)s, %(metric_name)s, %(status)s,
                %(numeric_value)s, %(text_value)s, %(details)s, %(error_message)s,
                %(created_on)s, %(created_by)s
            WHERE EXISTS (
                SELECT 1
                FROM public.rag_evaluation_execution AS execution
                JOIN public.rag_evaluation_case AS evaluation_case
                    ON evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
                WHERE execution.rag_eval_execution_id = %(rag_eval_execution_id)s
                    AND execution.rag_eval_case_id = %(rag_eval_case_id)s
                    AND evaluation_case.org_id = %(org_id)s
            )
            RETURNING rag_eval_metric_id
        """
        update: LiteralString = """
            UPDATE public.rag_evaluation_metric AS metric SET
                metric_name = %(metric_name)s,
                status = %(status)s,
                numeric_value = %(numeric_value)s,
                text_value = %(text_value)s,
                details = %(details)s,
                error_message = %(error_message)s
            WHERE metric.rag_eval_metric_id = %(rag_eval_metric_id)s
                AND metric.rag_eval_execution_id = %(rag_eval_execution_id)s
                AND EXISTS (
                    SELECT 1
                    FROM public.rag_evaluation_execution AS execution
                    JOIN public.rag_evaluation_case AS evaluation_case
                        ON evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
                    WHERE execution.rag_eval_execution_id = metric.rag_eval_execution_id
                        AND execution.rag_eval_case_id = %(rag_eval_case_id)s
                        AND evaluation_case.org_id = %(org_id)s
                )
            RETURNING rag_eval_metric_id
        """
        return await self._save_checked(
            insert,
            update,
            metric.to_dict(),
            key_field="rag_eval_metric_id",
            json_fields=("details",),
            entity_name="metric",
            extra_params={
                "rag_eval_case_id": rag_eval_case_id,
                "org_id": org_id,
            },
        )

    async def delete(
        self,
        rag_eval_metric_id: int,
        rag_eval_execution_id: int,
        rag_eval_case_id: int,
        org_id: int,
    ) -> bool:
        """Delete a metric through its execution, case, and organization.

        Args:
            rag_eval_metric_id: Primary key of the metric to delete.
            rag_eval_execution_id: Execution that must own the metric.
            rag_eval_case_id: Case that must own the execution.
            org_id: Organization that must own the case.

        Returns:
            True when a metric was deleted, otherwise False.
        """
        sql: LiteralString = """
            DELETE FROM public.rag_evaluation_metric AS metric
            USING public.rag_evaluation_execution AS execution,
                  public.rag_evaluation_case AS evaluation_case
            WHERE metric.rag_eval_metric_id = %s
                AND metric.rag_eval_execution_id = %s
                AND execution.rag_eval_execution_id = metric.rag_eval_execution_id
                AND execution.rag_eval_case_id = %s
                AND evaluation_case.rag_eval_case_id = execution.rag_eval_case_id
                AND evaluation_case.org_id = %s
        """
        return await self._delete_scoped(
            sql,
            (rag_eval_metric_id, rag_eval_execution_id, rag_eval_case_id, org_id),
        )
