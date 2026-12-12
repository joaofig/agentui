from typing import Any, LiteralString, cast

from psycopg.types.json import Jsonb

from src.repositories.postgres.base import PostgresRepositoryAsync


class RagEvaluationRepository(PostgresRepositoryAsync):
    """Shared PostgreSQL behavior for RAG evaluation repositories."""

    async def _save_checked(
        self,
        insert: LiteralString,
        update: LiteralString,
        values: dict[str, Any],
        key_field: str,
        json_fields: tuple[str, ...],
        entity_name: str,
        extra_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Save a row and fail when a scoped insert or update matches no row.

        Args:
            insert: Parameterized insert statement with a `RETURNING` clause.
            update: Parameterized update statement with a `RETURNING` clause.
            values: Values mapped from the DTO, retained in native Python form.
            key_field: Primary-key field returned by PostgreSQL.
            json_fields: Values that require psycopg's JSONB adapter.
            entity_name: Human-readable record name used in errors.
            extra_params: Additional ownership parameters used only by SQL.

        Returns:
            The input mapping with its generated or verified primary key.

        Raises:
            ValueError: If no row is returned within the requested ownership scope.
        """
        params = values.copy()
        if extra_params:
            params.update(extra_params)
        for field in json_fields:
            if params[field] is not None:
                params[field] = Jsonb(params[field])

        statement = update if values.get(key_field, 0) > 0 else insert
        async with self._connection() as conn:
            if conn:
                async with conn.cursor() as cur:
                    await cur.execute(statement, params)
                    row = await cur.fetchone()
                    if row is None:
                        raise ValueError(
                            f"Cannot save {entity_name}: record does not exist or "
                            "is outside the requested ownership scope."
                        )
                    result = values.copy()
                    result[key_field] = cast(dict[str, Any], row)[key_field]
                    return result
        raise ValueError(
            f"Cannot save {entity_name}: record does not exist or "
            "is outside the requested ownership scope."
        )

    async def _delete_scoped(
        self, statement: LiteralString, params: tuple[int, ...]
    ) -> bool:
        """Delete a row through an ownership-scoped statement.

        Args:
            statement: Parameterized delete statement.
            params: Positional values bound to the statement.

        Returns:
            True when a row was deleted, otherwise False.
        """
        async with self._connection() as conn:
            if conn:
                async with conn.cursor() as cur:
                    await cur.execute(statement, params)
                    return cur.rowcount > 0
        return False
