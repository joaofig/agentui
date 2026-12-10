import asyncio
import os

from nicemvvm.tools.singleton import singleton
from psycopg import AsyncConnection, Connection, rows
from psycopg_pool import AsyncConnectionPool, ConnectionPool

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


def _reset_sync_connection(conn: Connection) -> None:
    """Clear server-side session state before a sync connection is reused."""
    if not conn.autocommit:
        conn.autocommit = True
    try:
        conn.execute("DISCARD ALL")
    finally:
        conn.autocommit = False


@singleton
class PostgresPool:
    _async_pool: AsyncConnectionPool | None = None
    _sync_pool: ConnectionPool | None = None
    _async_leases: set[int] = set()
    _sync_leases: set[int] = set()

    def __init__(self):
        self._async_pool = None
        self._sync_pool = None

    def __del__(self):
        if self._sync_pool is not None:
            self._sync_pool.close()
        if self._async_pool is not None:
            asyncio.run(self._async_pool.close())

    async def open_async(self) -> AsyncConnectionPool | None:
        if self._async_pool is None:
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
            self._async_pool = pool
        return self._async_pool

    def open_sync(self) -> ConnectionPool | None:
        if self._sync_pool is None:
            min_size, max_size, timeout = _pool_settings()
            pool = ConnectionPool(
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
                reset=_reset_sync_connection,
            )
            try:
                pool.open(wait=True, timeout=timeout)
            except BaseException:
                pool.close()
                raise
            self._sync_pool = pool
        return self._sync_pool
