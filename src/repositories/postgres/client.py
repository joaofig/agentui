import asyncio
import os

from dotenv import load_dotenv
from psycopg import AsyncConnection, Connection, rows
from psycopg_pool import AsyncConnectionPool, ConnectionPool

ASYNC_POOL_MIN_SIZE = 1
ASYNC_POOL_MAX_SIZE = 10
ASYNC_POOL_TIMEOUT = 30.0

_async_pool: AsyncConnectionPool | None = None
_sync_pool: ConnectionPool | None = None
_async_leases: set[int] = set()
_sync_leases: set[int] = set()


def get_postgres_dsn() -> str:
    """Build the PostgreSQL DSN from the configured environment variables.

    Returns:
        The PostgreSQL DSN.

    Raises:
        ValueError: If neither a URL nor the required connection values are set.
    """
    load_dotenv()
    dsn = os.getenv("POSTGRES_URL")
    if dsn:
        return dsn

    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    database = os.getenv("POSTGRES_DB")
    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")

    if not database or not user or not password:
        raise ValueError(
            "POSTGRES_URL or (POSTGRES_DB, POSTGRES_USER, and POSTGRES_PASSWORD) "
            "must be set in environment variables."
        )

    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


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


def get_async_postgres_pool() -> AsyncConnectionPool:
    """Return the initialized asynchronous PostgreSQL pool.

    Returns:
        The open asynchronous connection pool.

    Raises:
        RuntimeError: If application startup has not opened the pool.
    """
    if _async_pool is None:
        raise RuntimeError("The asynchronous PostgreSQL pool has not been opened.")
    return _async_pool


async def open_postgres_pool_async() -> None:
    """Create and open the application-wide asynchronous PostgreSQL pool."""
    global _async_pool
    if _async_pool is not None:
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
    _async_pool = pool


async def close_postgres_pools() -> None:
    """Close both PostgreSQL pools and release their connections."""
    global _async_pool, _sync_pool
    async_pool, sync_pool = _async_pool, _sync_pool
    _async_pool = None
    _sync_pool = None
    _async_leases.clear()
    _sync_leases.clear()

    if async_pool is not None:
        await async_pool.close()
    if sync_pool is not None:
        await asyncio.to_thread(sync_pool.close)


async def get_postgres_client_async() -> AsyncConnection:
    """Check out an asynchronous connection from the application pool.

    Returns:
        A connection lease that must be returned with
        `release_postgres_client_async`.
    """
    conn = await get_async_postgres_pool().getconn()
    _async_leases.add(id(conn))
    return conn


async def release_postgres_client_async(conn: AsyncConnection) -> None:
    """Return an application-owned async connection lease to its pool.

    Args:
        conn: Connection to return. Non-pool connections are left untouched.
    """
    if id(conn) in _async_leases:
        _async_leases.remove(id(conn))
        await get_async_postgres_pool().putconn(conn)


def get_postgres_client_sync() -> Connection:
    """Check out a synchronous connection from a lazily opened pool.

    Returns:
        A connection lease that must be returned with
        `release_postgres_client_sync`.
    """
    global _sync_pool
    if _sync_pool is None:
        min_size, max_size, timeout = _pool_settings()
        _sync_pool = ConnectionPool(
            get_postgres_dsn(),
            min_size=min_size,
            max_size=max_size,
            timeout=timeout,
            open=False,
            kwargs={
                "row_factory": rows.dict_row,
                "prepare_threshold": None,
            },
            reset=_reset_sync_connection,
        )
        _sync_pool.open(wait=True, timeout=timeout)

    conn = _sync_pool.getconn()
    _sync_leases.add(id(conn))
    return conn


def release_postgres_client_sync(conn: Connection) -> None:
    """Return an application-owned sync connection lease to its pool.

    Args:
        conn: Connection to return. Non-pool connections are left untouched.
    """
    if id(conn) in _sync_leases and _sync_pool is not None:
        _sync_leases.remove(id(conn))
        _sync_pool.putconn(conn)
