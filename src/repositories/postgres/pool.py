import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from nicemvvm.tools.singleton import singleton
from psycopg import AsyncConnection, rows
from psycopg_pool import AsyncConnectionPool

from src.repositories.postgres.client import get_postgres_dsn

ASYNC_POOL_MIN_SIZE = 1
ASYNC_POOL_MAX_SIZE = 10
ASYNC_POOL_TIMEOUT = 30.0


def _pool_settings() -> tuple[int, int, float]:
    """Read and validate the pool limits and checkout timeout.

    Returns:
        The minimum size, maximum size, and checkout timeout.

    Raises:
        ValueError: If a configured pool limit or timeout is invalid.
    """
    min_size = int(os.getenv("POSTGRES_POOL_MIN_SIZE", ASYNC_POOL_MIN_SIZE))
    max_size = int(os.getenv("POSTGRES_POOL_MAX_SIZE", ASYNC_POOL_MAX_SIZE))
    timeout = float(os.getenv("POSTGRES_POOL_TIMEOUT", ASYNC_POOL_TIMEOUT))
    if min_size < 0 or max_size < 1 or min_size > max_size or timeout <= 0:
        raise ValueError(
            "PostgreSQL pool settings require 0 <= min_size <= max_size, "
            "max_size >= 1, and timeout > 0."
        )
    return min_size, max_size, timeout


async def _reset_async_connection(conn: AsyncConnection) -> None:
    """Clear server-side session state before an async connection is reused."""
    if not conn.autocommit:
        await conn.set_autocommit(True)
    try:
        await conn.execute("DISCARD ALL")
    finally:
        await conn.set_autocommit(False)


@singleton
class PostgresPool:
    """Own the application-wide async pool used by interactive code.

    The pool lives in the NiceGUI server process only. Code running under
    `run.cpu_bound` executes in worker processes and must open its own ad-hoc
    connections with `connect_postgres_sync` instead.
    """

    def __init__(self) -> None:
        self._pool: AsyncConnectionPool | None = None
        self._leases: set[int] = set()

    @property
    def pool(self) -> AsyncConnectionPool:
        """Return the open asynchronous pool.

        Returns:
            The open asynchronous connection pool.

        Raises:
            RuntimeError: If application startup has not opened the pool.
        """
        if self._pool is None:
            raise RuntimeError("The asynchronous PostgreSQL pool has not been opened.")
        return self._pool

    async def open(self) -> None:
        """Create and open the pool; later calls are no-ops."""
        if self._pool is not None:
            return

        min_size, max_size, timeout = _pool_settings()
        pool = AsyncConnectionPool(
            get_postgres_dsn(),
            min_size=min_size,
            max_size=max_size,
            timeout=timeout,
            open=False,
            kwargs={
                "row_factory": rows.dict_row,
                # DISCARD ALL clears prepared statements along with other session state.
                "prepare_threshold": None,
            },
            reset=_reset_async_connection,
        )
        try:
            await pool.open(wait=True, timeout=timeout)
        except BaseException:
            await pool.close()
            raise
        self._pool = pool

    async def close(self) -> None:
        """Close the pool and forget any outstanding leases."""
        pool, self._pool = self._pool, None
        self._leases.clear()
        if pool is not None:
            await pool.close()

    async def getconn(self) -> AsyncConnection:
        """Check out a connection from the pool.

        Returns:
            A connection lease that must be returned with `putconn`.
        """
        conn = await self.pool.getconn()
        self._leases.add(id(conn))
        return conn

    async def putconn(self, conn: AsyncConnection) -> None:
        """Return a connection lease to the pool.

        Args:
            conn: Connection to return. Non-pool connections are left untouched.
        """
        if id(conn) in self._leases:
            self._leases.remove(id(conn))
            await self.pool.putconn(conn)

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[AsyncConnection]:
        """Yield a pooled connection with transaction handling.

        Yields:
            A checked-out connection. Successful work is committed and failures
            are rolled back before the connection is returned to the pool.
        """
        async with self.pool.connection() as conn:
            yield conn
