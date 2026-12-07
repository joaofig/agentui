import asyncio
import os
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, call, patch

from src.repositories.postgres import client as postgres_client
from src.repositories.postgres.base import PostgresRepositoryAsync
from src.viewmodels.sql import run_query


class PostgresPoolSettingsTests(unittest.TestCase):
    def test_builds_dsn_from_url(self) -> None:
        """Use POSTGRES_URL when it is configured."""
        with (
            patch.dict(os.environ, {"POSTGRES_URL": "postgresql://db/app"}, clear=True),
            patch.object(postgres_client, "load_dotenv"),
        ):
            self.assertEqual(postgres_client.get_postgres_dsn(), "postgresql://db/app")

    def test_rejects_invalid_pool_bounds(self) -> None:
        """Reject a minimum pool size larger than its maximum."""
        with (
            patch.dict(
                os.environ,
                {
                    "POSTGRES_POOL_MIN_SIZE": "4",
                    "POSTGRES_POOL_MAX_SIZE": "3",
                    "POSTGRES_POOL_TIMEOUT": "10",
                },
                clear=True,
            ),
            self.assertRaisesRegex(ValueError, "pool settings"),
        ):
            postgres_client._pool_settings()


class PostgresPoolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        await postgres_client.close_postgres_pools()

    async def asyncTearDown(self) -> None:
        await postgres_client.close_postgres_pools()

    async def test_opens_bounded_async_pool_and_closes_it(self) -> None:
        """Open once with configured bounds and close during shutdown."""
        pool = MagicMock()
        pool.open = AsyncMock()
        pool.close = AsyncMock()
        with (
            patch.object(postgres_client, "_pool_settings", return_value=(2, 8, 12.0)),
            patch.object(
                postgres_client, "get_postgres_dsn", return_value="postgresql://db/app"
            ),
            patch.object(
                postgres_client, "AsyncConnectionPool", return_value=pool
            ) as factory,
        ):
            await postgres_client.open_postgres_pool_async()
            await postgres_client.open_postgres_pool_async()

            factory.assert_called_once()
            self.assertEqual(factory.call_args.kwargs["min_size"], 2)
            self.assertEqual(factory.call_args.kwargs["max_size"], 8)
            self.assertEqual(factory.call_args.kwargs["timeout"], 12.0)
            self.assertEqual(
                factory.call_args.kwargs["kwargs"]["row_factory"],
                postgres_client.rows.dict_row,
            )
            self.assertIsNone(factory.call_args.kwargs["kwargs"]["prepare_threshold"])
            pool.open.assert_awaited_once_with(wait=True, timeout=12.0)

            await postgres_client.close_postgres_pools()

        pool.close.assert_awaited_once()
        self.assertIsNone(postgres_client._async_pool)

    async def test_failed_pool_open_cleans_up_and_can_retry(self) -> None:
        """Do not retain a pool instance if startup cannot open it."""
        pool = MagicMock()
        pool.open = AsyncMock(side_effect=RuntimeError("database unavailable"))
        pool.close = AsyncMock()
        with (
            patch.object(postgres_client, "_pool_settings", return_value=(1, 5, 2.0)),
            patch.object(postgres_client, "get_postgres_dsn", return_value="dsn"),
            patch.object(postgres_client, "AsyncConnectionPool", return_value=pool),
            self.assertRaisesRegex(RuntimeError, "database unavailable"),
        ):
            await postgres_client.open_postgres_pool_async()

        pool.close.assert_awaited_once()
        self.assertIsNone(postgres_client._async_pool)

    async def test_concurrent_checkouts_are_returned_to_the_pool(self) -> None:
        """Track and return concurrent async connection leases independently."""
        conn_one, conn_two = object(), object()
        pool = MagicMock()
        pool.getconn = AsyncMock(side_effect=[conn_one, conn_two])
        pool.putconn = AsyncMock()
        pool.close = AsyncMock()
        postgres_client._async_pool = pool

        leases = await asyncio.gather(
            postgres_client.get_postgres_client_async(),
            postgres_client.get_postgres_client_async(),
        )
        self.assertEqual(leases, [conn_one, conn_two])

        await asyncio.gather(
            *(postgres_client.release_postgres_client_async(conn) for conn in leases)
        )

        self.assertEqual(pool.putconn.await_count, 2)
        self.assertFalse(postgres_client._async_leases)

    async def test_checkout_timeout_is_propagated_without_a_lease(self) -> None:
        """Propagate pool exhaustion without recording a connection lease."""
        pool = MagicMock()
        pool.getconn = AsyncMock(side_effect=TimeoutError("pool exhausted"))
        pool.close = AsyncMock()
        postgres_client._async_pool = pool

        with self.assertRaisesRegex(TimeoutError, "pool exhausted"):
            await postgres_client.get_postgres_client_async()

        self.assertFalse(postgres_client._async_leases)

    async def test_reset_discards_session_state(self) -> None:
        """Run DISCARD ALL outside a transaction before returning a connection."""
        conn = MagicMock()
        conn.autocommit = False
        conn.set_autocommit = AsyncMock()
        conn.execute = AsyncMock()

        await postgres_client._reset_async_connection(conn)

        conn.set_autocommit.assert_has_awaits([call(True), call(False)])
        conn.execute.assert_awaited_once_with("DISCARD ALL")

    async def test_sync_pool_is_lazy_and_returns_each_lease(self) -> None:
        """Create the synchronous pool on first use and return its leases."""
        conn_one, conn_two = object(), object()
        pool = MagicMock()
        pool.getconn.side_effect = [conn_one, conn_two]
        pool.open = MagicMock()
        pool.close = MagicMock()
        with (
            patch.object(postgres_client, "_pool_settings", return_value=(1, 4, 5.0)),
            patch.object(postgres_client, "get_postgres_dsn", return_value="dsn"),
            patch.object(
                postgres_client, "ConnectionPool", return_value=pool
            ) as factory,
        ):
            leases = [
                postgres_client.get_postgres_client_sync(),
                postgres_client.get_postgres_client_sync(),
            ]
            self.assertEqual(leases, [conn_one, conn_two])
            factory.assert_called_once()

            for conn in leases:
                postgres_client.release_postgres_client_sync(conn)

        self.assertEqual(pool.putconn.call_count, 2)

    async def test_sql_console_query_uses_the_pool_context(self) -> None:
        """Run SQL-console queries inside a checked-out pool context."""
        cursor = MagicMock()
        cursor.__aenter__ = AsyncMock(return_value=cursor)
        cursor.__aexit__ = AsyncMock(return_value=False)
        cursor.execute = AsyncMock()
        cursor.fetchall = AsyncMock(return_value=[{"id": 7}])
        cursor.description = ["id"]
        conn = MagicMock()
        conn.cursor.return_value = cursor
        pool = MagicMock()

        @asynccontextmanager
        async def connection():
            yield conn

        pool.connection = connection

        with patch(
            "src.repositories.postgres.base.get_async_postgres_pool", return_value=pool
        ):
            records, schema = await run_query("SELECT 7 AS id")

        self.assertEqual(records, [{"id": 7}])
        self.assertEqual(schema, ["id"])
        cursor.execute.assert_awaited_once_with("SELECT 7 AS id")

    async def test_repository_rolls_back_and_releases_after_failure(self) -> None:
        """Roll back failed repository work and return the checked-out lease."""
        conn = MagicMock()
        conn.commit = AsyncMock()
        conn.rollback = AsyncMock()
        repository = PostgresRepositoryAsync()
        repository.connect = AsyncMock(return_value=conn)  # type: ignore[method-assign]

        with (
            patch(
                "src.repositories.postgres.base.release_postgres_client_async",
                new_callable=AsyncMock,
            ) as release,
            self.assertRaisesRegex(RuntimeError, "query failed"),
        ):
            async with repository._connection():
                raise RuntimeError("query failed")

        conn.rollback.assert_awaited_once()
        conn.commit.assert_not_awaited()
        release.assert_awaited_once_with(conn)
