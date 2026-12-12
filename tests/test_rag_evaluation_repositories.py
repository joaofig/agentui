import unittest
from typing import Any
from unittest.mock import AsyncMock

from psycopg.types.json import Jsonb

from src.dtos.rag_evaluation_case import RagEvaluationCaseDTO
from src.dtos.rag_evaluation_execution import RagEvaluationExecutionDTO
from src.dtos.rag_evaluation_metric import RagEvaluationMetricDTO
from src.repositories.postgres.rag_evaluation_case import (
    RagEvaluationCaseRepository,
)
from src.repositories.postgres.rag_evaluation_execution import (
    RagEvaluationExecutionRepository,
)
from src.repositories.postgres.rag_evaluation_metric import (
    RagEvaluationMetricRepository,
)


class FakeCursor:
    def __init__(
        self,
        rows: list[dict[str, Any]] | None = None,
        returned_row: dict[str, int] | None = None,
        rowcount: int = 0,
    ) -> None:
        """Record SQL and provide configured rows for repository operations.

        Args:
            rows: Rows returned by select statements.
            returned_row: Row returned by a checked insert or update.
            rowcount: Number of rows affected by a delete.
        """
        self.rows = rows or []
        self.returned_row = returned_row
        self.rowcount = rowcount
        self.calls: list[tuple[str, Any]] = []

    async def __aenter__(self) -> FakeCursor:
        """Enter the asynchronous cursor context manager.

        Returns:
            This cursor.
        """
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Exit the asynchronous cursor context manager.

        Args:
            args: Exception information supplied by the context manager.
        """
        return None

    async def execute(self, query: str, params: Any = None) -> FakeCursor:
        """Record a query and its bound parameters.

        Args:
            query: SQL statement to record.
            params: Values bound to the SQL statement.

        Returns:
            This cursor.
        """
        recorded_params = params.copy() if isinstance(params, dict) else params
        self.calls.append((query, recorded_params))
        return self

    async def fetchall(self) -> list[dict[str, Any]]:
        """Return the configured select rows."""
        return self.rows

    async def fetchone(self) -> dict[str, int] | None:
        """Return the configured checked-write row."""
        return self.returned_row


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        """Create a connection that provides the supplied cursor.

        Args:
            cursor: Cursor instance used for all connection operations.
        """
        self.cursor_instance = cursor
        self.commit_calls = 0
        self.rollback_calls = 0

    def cursor(self) -> FakeCursor:
        """Return the cursor used by this connection."""
        return self.cursor_instance

    async def commit(self) -> None:
        """Count a simulated transaction commit."""
        self.commit_calls += 1

    async def rollback(self) -> None:
        """Count a simulated transaction rollback."""
        self.rollback_calls += 1


class RagEvaluationRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def create_repository(
        self, repository_type: type, cursor: FakeCursor
    ) -> tuple[Any, FakeConnection]:
        """Create a repository wired to an in-memory async connection.

        Args:
            repository_type: Repository class to instantiate.
            cursor: Cursor used to record queries and return test data.

        Returns:
            The configured repository and its fake connection.
        """
        repository = repository_type()
        connection = FakeConnection(cursor)
        repository.connect = AsyncMock(return_value=connection)  # type: ignore[method-assign]
        return repository, connection

    def make_case(self, case_id: int = 0) -> RagEvaluationCaseDTO:
        """Create a representative case DTO."""
        return RagEvaluationCaseDTO(
            rag_eval_case_id=case_id,
            org_id=9,
            title="Billing evaluation",
            user_input="How does billing work?",
            reference_contexts=["Billing is monthly."],
            created_by="creator",
            updated_by="editor",
        )

    def make_execution(self, execution_id: int = 0) -> RagEvaluationExecutionDTO:
        """Create a representative execution DTO."""
        return RagEvaluationExecutionDTO(
            rag_eval_execution_id=execution_id,
            rag_eval_case_id=4,
            user_input="How does billing work?",
            response="Billing is monthly.",
            retrieved_contexts=["Billing is monthly."],
            retrieval_metadata=[{"document_id": 2, "score": 0.9}],
            configuration={"model": "model-x"},
            created_by="creator",
            updated_by="editor",
        )

    def make_metric(self, metric_id: int = 0) -> RagEvaluationMetricDTO:
        """Create a representative metric DTO."""
        return RagEvaluationMetricDTO(
            rag_eval_metric_id=metric_id,
            rag_eval_execution_id=7,
            metric_name="faithfulness",
            status="succeeded",
            numeric_value=0.9,
            details={"threshold": 0.5},
            created_by="creator",
        )

    async def test_case_list_and_load_are_scoped_to_organization(self) -> None:
        """Map case rows and include the organization in both read queries."""
        case = self.make_case(case_id=4)
        cursor = FakeCursor(rows=[case.to_dict()])
        repository, _ = self.create_repository(RagEvaluationCaseRepository, cursor)

        listed = await repository.list(org_id=9)
        loaded = await repository.load(rag_eval_case_id=4, org_id=9)

        self.assertEqual(listed, [case])
        self.assertEqual(loaded, case)
        list_query, list_params = cursor.calls[0]
        load_query, load_params = cursor.calls[1]
        self.assertIn("org_id = %s", " ".join(list_query.split()))
        self.assertIn("rag_eval_case_id = %s", " ".join(load_query.split()))
        self.assertIn("org_id = %s", " ".join(load_query.split()))
        self.assertEqual(list_params, (9,))
        self.assertEqual(load_params, (4, 9))

    async def test_case_load_returns_none_when_missing(self) -> None:
        """Return None when a case is absent or not owned by the organization."""
        repository, _ = self.create_repository(
            RagEvaluationCaseRepository, FakeCursor()
        )

        self.assertIsNone(await repository.load(rag_eval_case_id=99, org_id=9))

    async def test_case_save_adapts_json_and_checks_insert_and_update(self) -> None:
        """Return generated IDs and preserve JSON and creation fields on updates."""
        case = self.make_case()
        case.reference_contexts = []
        insert_cursor = FakeCursor(returned_row={"rag_eval_case_id": 41})
        insert_repository, _ = self.create_repository(
            RagEvaluationCaseRepository, insert_cursor
        )

        inserted = await insert_repository.save(case)

        query, params = insert_cursor.calls[0]
        self.assertEqual(inserted["rag_eval_case_id"], 41)
        self.assertEqual(inserted["reference_contexts"], [])
        self.assertIn("RETURNING rag_eval_case_id", query)
        self.assertIsInstance(params["reference_contexts"], Jsonb)
        self.assertEqual(params["reference_contexts"].obj, [])

        existing = self.make_case(case_id=41)
        existing.reference_contexts = None
        update_cursor = FakeCursor(returned_row={"rag_eval_case_id": 41})
        update_repository, _ = self.create_repository(
            RagEvaluationCaseRepository, update_cursor
        )

        updated = await update_repository.save(existing)

        update_query, update_params = update_cursor.calls[0]
        update_set = " ".join(update_query.split()).split("WHERE", maxsplit=1)[0]
        self.assertEqual(updated["rag_eval_case_id"], 41)
        self.assertIsNone(update_params["reference_contexts"])
        self.assertNotIn("created_on =", update_set)
        self.assertNotIn("created_by =", update_set)
        self.assertNotIn("org_id =", update_set)
        self.assertIn("AND org_id = %(org_id)s", " ".join(update_query.split()))

    async def test_case_save_rejects_unmatched_update(self) -> None:
        """Raise when an update does not match an organization-owned case."""
        repository, connection = self.create_repository(
            RagEvaluationCaseRepository, FakeCursor()
        )

        with self.assertRaisesRegex(ValueError, "case.*ownership"):
            await repository.save(self.make_case(case_id=99))

        self.assertEqual(connection.rollback_calls, 1)

    async def test_case_delete_reports_scoped_result(self) -> None:
        """Return the delete result and constrain it to the organization."""
        cursor = FakeCursor(rowcount=1)
        repository, _ = self.create_repository(RagEvaluationCaseRepository, cursor)

        self.assertTrue(await repository.delete(rag_eval_case_id=4, org_id=9))
        query, params = cursor.calls[0]
        self.assertIn("org_id = %s", " ".join(query.split()))
        self.assertEqual(params, (4, 9))

        missing_repository, _ = self.create_repository(
            RagEvaluationCaseRepository, FakeCursor(rowcount=0)
        )
        self.assertFalse(await missing_repository.delete(rag_eval_case_id=99, org_id=9))

    async def test_execution_reads_are_scoped_through_case_and_organization(
        self,
    ) -> None:
        """Map execution rows only when their owning case belongs to the org."""
        execution = self.make_execution(execution_id=7)
        cursor = FakeCursor(rows=[execution.to_dict()])
        repository, _ = self.create_repository(RagEvaluationExecutionRepository, cursor)

        listed = await repository.list(rag_eval_case_id=4, org_id=9)
        loaded = await repository.load(
            rag_eval_execution_id=7, rag_eval_case_id=4, org_id=9
        )

        self.assertEqual(listed, [execution])
        self.assertEqual(loaded, execution)
        for query, params in cursor.calls:
            normalized = " ".join(query.split())
            self.assertIn("JOIN public.rag_evaluation_case", normalized)
            self.assertIn("org_id = %s", normalized)
            self.assertEqual(params[-2:], (4, 9) if len(params) == 3 else params)

    async def test_execution_load_returns_none_when_parent_scope_does_not_match(
        self,
    ) -> None:
        """Return None when the execution is missing or outside its case scope."""
        repository, _ = self.create_repository(
            RagEvaluationExecutionRepository, FakeCursor()
        )

        self.assertIsNone(
            await repository.load(
                rag_eval_execution_id=99, rag_eval_case_id=4, org_id=9
            )
        )

    async def test_execution_save_adapts_json_and_prevents_parent_moves(self) -> None:
        """Adapt JSONB inputs and keep existing execution parent and audit data."""
        execution = self.make_execution()
        execution.reference_contexts = None
        execution.retrieved_contexts = []
        execution.retrieval_metadata = []
        execution.configuration = {}
        cursor = FakeCursor(returned_row={"rag_eval_execution_id": 71})
        repository, _ = self.create_repository(RagEvaluationExecutionRepository, cursor)

        inserted = await repository.save(execution, org_id=9)

        query, params = cursor.calls[0]
        self.assertEqual(inserted["rag_eval_execution_id"], 71)
        self.assertIsNone(params["reference_contexts"])
        for field in ("retrieved_contexts", "retrieval_metadata", "configuration"):
            self.assertIsInstance(params[field], Jsonb)
        self.assertEqual(params["retrieved_contexts"].obj, [])
        self.assertEqual(params["configuration"].obj, {})
        self.assertIn("FROM public.rag_evaluation_case", " ".join(query.split()))
        self.assertIn("RETURNING rag_eval_execution_id", query)

        existing = self.make_execution(execution_id=71)
        update_cursor = FakeCursor(returned_row={"rag_eval_execution_id": 71})
        update_repository, _ = self.create_repository(
            RagEvaluationExecutionRepository, update_cursor
        )
        await update_repository.save(existing, org_id=9)

        update_query, _ = update_cursor.calls[0]
        normalized = " ".join(update_query.split())
        update_set = normalized.split("WHERE", maxsplit=1)[0]
        self.assertIn("execution.rag_eval_case_id = %(rag_eval_case_id)s", normalized)
        self.assertNotIn("rag_eval_case_id =", update_set)
        self.assertNotIn("created_on =", update_set)
        self.assertNotIn("created_by =", update_set)

    async def test_execution_save_rejects_unmatched_parent_or_update(self) -> None:
        """Raise when an execution write is not in the requested ownership chain."""
        repository, connection = self.create_repository(
            RagEvaluationExecutionRepository, FakeCursor()
        )

        with self.assertRaisesRegex(ValueError, "execution.*ownership"):
            await repository.save(self.make_execution(execution_id=71), org_id=9)

        self.assertEqual(connection.rollback_calls, 1)

    async def test_execution_delete_checks_case_and_organization(self) -> None:
        """Delete an execution only through its organization-owned case."""
        cursor = FakeCursor(rowcount=1)
        repository, _ = self.create_repository(RagEvaluationExecutionRepository, cursor)

        self.assertTrue(
            await repository.delete(
                rag_eval_execution_id=7, rag_eval_case_id=4, org_id=9
            )
        )
        query, params = cursor.calls[0]
        normalized = " ".join(query.split())
        self.assertIn("USING public.rag_evaluation_case", normalized)
        self.assertEqual(params, (7, 4, 9))
        missing_repository, _ = self.create_repository(
            RagEvaluationExecutionRepository, FakeCursor(rowcount=0)
        )
        self.assertFalse(
            await missing_repository.delete(
                rag_eval_execution_id=99, rag_eval_case_id=4, org_id=9
            )
        )

    async def test_metric_reads_are_scoped_through_execution_and_case(self) -> None:
        """Map metric rows only for the requested case and organization."""
        metric = self.make_metric(metric_id=3)
        cursor = FakeCursor(rows=[metric.to_dict()])
        repository, _ = self.create_repository(RagEvaluationMetricRepository, cursor)

        listed = await repository.list(
            rag_eval_execution_id=7, rag_eval_case_id=4, org_id=9
        )
        loaded = await repository.load(
            rag_eval_metric_id=3,
            rag_eval_execution_id=7,
            rag_eval_case_id=4,
            org_id=9,
        )

        self.assertEqual(listed, [metric])
        self.assertEqual(loaded, metric)
        for query, _ in cursor.calls:
            normalized = " ".join(query.split())
            self.assertIn("JOIN public.rag_evaluation_execution", normalized)
            self.assertIn("JOIN public.rag_evaluation_case", normalized)
            self.assertIn("org_id = %s", normalized)

    async def test_metric_load_returns_none_when_missing(self) -> None:
        """Return None when the metric or any part of its owner chain is absent."""
        repository, _ = self.create_repository(
            RagEvaluationMetricRepository, FakeCursor()
        )

        self.assertIsNone(
            await repository.load(
                rag_eval_metric_id=99,
                rag_eval_execution_id=7,
                rag_eval_case_id=4,
                org_id=9,
            )
        )

    async def test_metric_save_checks_owners_and_does_not_move_parent(self) -> None:
        """Insert a metric with JSON details and constrain updates to its parent."""
        metric = self.make_metric()
        metric.details = {}
        cursor = FakeCursor(returned_row={"rag_eval_metric_id": 31})
        repository, _ = self.create_repository(RagEvaluationMetricRepository, cursor)

        inserted = await repository.save(metric, rag_eval_case_id=4, org_id=9)

        query, params = cursor.calls[0]
        self.assertEqual(inserted["rag_eval_metric_id"], 31)
        self.assertIsInstance(params["details"], Jsonb)
        self.assertEqual(params["details"].obj, {})
        self.assertIn("JOIN public.rag_evaluation_case", " ".join(query.split()))
        self.assertIn("RETURNING rag_eval_metric_id", query)

        existing = self.make_metric(metric_id=31)
        update_cursor = FakeCursor(returned_row={"rag_eval_metric_id": 31})
        update_repository, _ = self.create_repository(
            RagEvaluationMetricRepository, update_cursor
        )
        await update_repository.save(existing, rag_eval_case_id=4, org_id=9)

        update_query, _ = update_cursor.calls[0]
        normalized = " ".join(update_query.split())
        update_set = normalized.split("WHERE", maxsplit=1)[0]
        self.assertIn(
            "metric.rag_eval_execution_id = %(rag_eval_execution_id)s", normalized
        )
        self.assertNotIn("rag_eval_execution_id =", update_set)
        self.assertNotIn("created_on =", update_set)
        self.assertNotIn("created_by =", update_set)

    async def test_metric_save_rejects_unmatched_owner_chain(self) -> None:
        """Raise when the metric's execution is not under the requested case."""
        repository, connection = self.create_repository(
            RagEvaluationMetricRepository, FakeCursor()
        )

        with self.assertRaisesRegex(ValueError, "metric.*ownership"):
            await repository.save(self.make_metric(), rag_eval_case_id=4, org_id=9)

        self.assertEqual(connection.rollback_calls, 1)

    async def test_metric_delete_checks_full_owner_chain(self) -> None:
        """Delete a metric only through its execution, case, and organization."""
        cursor = FakeCursor(rowcount=1)
        repository, _ = self.create_repository(RagEvaluationMetricRepository, cursor)

        self.assertTrue(
            await repository.delete(
                rag_eval_metric_id=3,
                rag_eval_execution_id=7,
                rag_eval_case_id=4,
                org_id=9,
            )
        )
        query, params = cursor.calls[0]
        normalized = " ".join(query.split())
        self.assertIn("USING public.rag_evaluation_execution", normalized)
        self.assertIn("public.rag_evaluation_case", normalized)
        self.assertEqual(params, (3, 7, 4, 9))
        missing_repository, _ = self.create_repository(
            RagEvaluationMetricRepository, FakeCursor(rowcount=0)
        )
        self.assertFalse(
            await missing_repository.delete(
                rag_eval_metric_id=99,
                rag_eval_execution_id=7,
                rag_eval_case_id=4,
                org_id=9,
            )
        )


if __name__ == "__main__":
    unittest.main()
