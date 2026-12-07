from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, LiteralString

from nicemvvm.tools.singleton import singleton
from psycopg import AsyncConnection, Connection

from src.repositories.postgres.client import (
    get_async_postgres_pool,
    get_postgres_client_async,
    get_postgres_client_sync,
    release_postgres_client_async,
    release_postgres_client_sync,
)


@singleton
class PostgresCentral:
    """Provide access to application-wide PostgreSQL connection pools."""

    async def connect_async(self) -> AsyncConnection:
        """Check out one asynchronous connection from the shared pool.

        Returns:
            An async connection lease that must be returned after use.
        """
        return await get_postgres_client_async()

    def connect_sync(self) -> Connection:
        """Check out one synchronous connection from the shared pool.

        Returns:
            A sync connection lease that must be returned after use.
        """
        return get_postgres_client_sync()

    async def release_async(self, conn: AsyncConnection) -> None:
        """Return an async connection lease to the shared pool.

        Args:
            conn: Connection lease to release.
        """
        await release_postgres_client_async(conn)

    def release_sync(self, conn: Connection) -> None:
        """Return a sync connection lease to the shared pool.

        Args:
            conn: Connection lease to release.
        """
        release_postgres_client_sync(conn)

    @asynccontextmanager
    async def connection_async(self) -> AsyncIterator[AsyncConnection]:
        """Yield a pooled async connection with transaction handling.

        Yields:
            A checked-out connection. Successful work is committed and failures
            are rolled back before the connection is returned to the pool.
        """
        async with get_async_postgres_pool().connection() as conn:
            yield conn


class PostgresRepositoryAsync:
    """Base class for asynchronous PostgreSQL repositories."""

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[AsyncConnection | None]:
        conn = await self.connect()
        try:
            yield conn
            if conn:
                await conn.commit()
        except BaseException:
            if conn:
                await conn.rollback()
            raise
        finally:
            if conn:
                await PostgresCentral().release_async(conn)

    async def connect(self) -> AsyncConnection:
        """Check out a connection for one repository operation.

        Returns:
            A connection lease from the application pool.
        """
        return await PostgresCentral().connect_async()

    async def execute_query(
        self, sql: LiteralString, params: tuple | list | None = None
    ) -> list[tuple[Any, ...]] | list[dict[Any, Any]]:
        """Execute a query and return rows when the statement produces them.

        Args:
            sql: SQL statement to execute.
            params: Optional positional or named query parameters.

        Returns:
            The rows returned by the statement, or an empty list.
        """
        async with self._connection() as conn:
            if conn:
                async with conn.cursor() as cur:
                    await cur.execute(sql, params)
                    if (
                        sql.strip().upper().startswith("SELECT")
                        or "RETURNING" in sql.upper()
                    ):
                        return await cur.fetchall()
        return []

    async def insert_or_update(
        self,
        insert: LiteralString,
        update: LiteralString,
        value: dict,
        key_field: str = "",
    ) -> dict:
        """Insert or update one row and return its resulting value mapping.

        Args:
            insert: Parameterized SQL used when the row has no identifier.
            update: Parameterized SQL used when the row already has an ID.
            value: Parameters and row values to persist.
            key_field: Identifier field used to choose insert or update.

        Returns:
            The input mapping, including an inserted identifier when returned.
        """
        if key_field:
            row_id = key_field
        else:
            row_id_fields = [k for k in value if k == "id" or k.endswith("_id")]
            row_id = row_id_fields[0] if row_id_fields else "id"

        async with self._connection() as conn:
            if conn:
                async with conn.cursor() as cur:
                    if value.get(row_id, 0) > 0:
                        await cur.execute(update, value)
                    else:
                        await cur.execute(insert, value)
                        result = await cur.fetchone()
                        if result:
                            value[row_id] = result[row_id]
        return value


class PostgresRepositorySync:
    """Base class for synchronous PostgreSQL repositories."""

    @contextmanager
    def _connection(self) -> Iterator[Connection]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            PostgresCentral().release_sync(conn)

    def connect(self) -> Connection:
        """Check out a connection for one repository operation.

        Returns:
            A connection lease from the application pool.
        """
        return PostgresCentral().connect_sync()

    def execute_query(
        self, sql: LiteralString, params: tuple | list | None = None
    ) -> list[tuple[Any, ...]] | list[dict[Any, Any]]:
        """Execute a query and return rows when the statement produces them.

        Args:
            sql: SQL statement to execute.
            params: Optional positional or named query parameters.

        Returns:
            The rows returned by the statement, or an empty list.
        """
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            if sql.strip().upper().startswith("SELECT") or "RETURNING" in sql.upper():
                return cur.fetchall()
        return []

    def insert_or_update(
        self,
        insert: LiteralString,
        update: LiteralString,
        value: dict,
        key_field: str = "",
    ) -> dict:
        """Insert or update one row and return its resulting value mapping.

        Args:
            insert: Parameterized SQL used when the row has no identifier.
            update: Parameterized SQL used when the row already has an ID.
            value: Parameters and row values to persist.
            key_field: Identifier field used to choose insert or update.

        Returns:
            The input mapping, including an inserted identifier when returned.
        """
        if key_field:
            row_id = key_field
        else:
            row_id_fields = [k for k in value if k == "id" or k.endswith("_id")]
            row_id = row_id_fields[0] if row_id_fields else "id"

        with self._connection() as conn, conn.cursor() as cur:
            if value.get(row_id, 0) > 0:
                cur.execute(update, value)
            else:
                cur.execute(insert, value)
                result = cur.fetchone()
                if result:
                    value[row_id] = result[row_id]
        return value
