import os

from dotenv import load_dotenv
from psycopg import Connection, rows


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


def connect_postgres_sync() -> Connection:
    """Open an ad-hoc synchronous connection outside the application pool.

    Use this from code running under `run.cpu_bound`: worker processes cannot
    share the server process's pool, so each opens and closes its own
    connection.

    Returns:
        A new connection that the caller must close.
    """
    return Connection.connect(get_postgres_dsn(), row_factory=rows.dict_row)
