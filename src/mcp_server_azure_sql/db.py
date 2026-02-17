"""Database connection management for Azure SQL MCP Server."""

import contextlib
import logging
import os
import threading
from typing import Any

import pyodbc
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Database configuration from environment variables
DB_SERVER = os.getenv("AZURE_SQL_SERVER", "")
DB_NAME = os.getenv("AZURE_SQL_DATABASE", "")
DB_USERNAME = os.getenv("AZURE_SQL_USERNAME", "")
DB_PASSWORD = os.getenv("AZURE_SQL_PASSWORD", "")
DB_DRIVER = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")


def get_connection_string() -> str:
    """Build Azure SQL connection string from environment variables."""
    return (
        f"Driver={{{DB_DRIVER}}};"
        f"Server=tcp:{DB_SERVER},1433;"
        f"Database={DB_NAME};"
        f"Uid={DB_USERNAME};"
        f"Pwd={DB_PASSWORD};"
        f"Encrypt=yes;"
        f"TrustServerCertificate=no;"
        f"Connection Timeout=30;"
    )


def validate_config() -> None:
    """Validate that required database configuration is present."""
    if not all([DB_SERVER, DB_NAME, DB_USERNAME, DB_PASSWORD]):
        raise RuntimeError(
            "Missing required environment variables: "
            "AZURE_SQL_SERVER, AZURE_SQL_DATABASE, AZURE_SQL_USERNAME, AZURE_SQL_PASSWORD"
        )


# ---------------------------------------------------------------------------
# Thread-safe connection pool (for HTTP transport with concurrent requests)
# ---------------------------------------------------------------------------
_pool_lock = threading.Lock()
_pool: dict[int, pyodbc.Connection] = {}


def get_pooled_connection() -> pyodbc.Connection:
    """Get a thread-local database connection (for HTTP mode)."""
    tid = threading.get_ident()
    with _pool_lock:
        conn = _pool.get(tid)
        if conn is not None:
            try:
                conn.execute("SELECT 1")
                return conn
            except Exception:
                with contextlib.suppress(Exception):
                    conn.close()
                del _pool[tid]
        new_conn = pyodbc.connect(get_connection_string())
        _pool[tid] = new_conn
        logger.info("Database connection established (thread %s)", tid)
        return new_conn


def close_all_pooled() -> None:
    """Close all pooled connections (called on shutdown)."""
    with _pool_lock:
        for conn in _pool.values():
            with contextlib.suppress(Exception):
                conn.close()
        _pool.clear()
        logger.info("All database connections closed")


# ---------------------------------------------------------------------------
# Single connection (for stdio transport with a single client)
# ---------------------------------------------------------------------------
_single_conn: pyodbc.Connection | None = None


def get_single_connection() -> pyodbc.Connection:
    """Get or create a single database connection (for stdio mode)."""
    global _single_conn
    if _single_conn is None:
        _single_conn = pyodbc.connect(get_connection_string())
        logger.info("Database connection established")
    return _single_conn


def close_single_connection() -> None:
    """Close the single connection (called on shutdown)."""
    global _single_conn
    if _single_conn is not None:
        _single_conn.close()
        _single_conn = None
        logger.info("Database connection closed")


# ---------------------------------------------------------------------------
# Query execution
# ---------------------------------------------------------------------------
def execute_query(
    query: str,
    params: tuple | None = None,
    *,
    get_connection=get_pooled_connection,
) -> list[dict[str, Any]]:
    """Execute a SQL query and return results as a list of dictionaries.

    Args:
        query: SQL query to execute.
        params: Optional query parameters for parameterized queries.
        get_connection: Callable that returns a pyodbc.Connection.

    Returns:
        List of row dictionaries for SELECT, or [{"rows_affected": N}] for DML.
    """
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)

        if cursor.description:
            columns = [col[0] for col in cursor.description]
            return [dict(zip(columns, row, strict=False)) for row in cursor.fetchall()]
        else:
            conn.commit()
            return [{"rows_affected": cursor.rowcount}]
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def handle_db_error(e: Exception) -> str:
    """Return a user-friendly error message for database exceptions."""
    if isinstance(e, pyodbc.ProgrammingError):
        return f"Error: SQL syntax error - {e}"
    if isinstance(e, pyodbc.IntegrityError):
        return f"Error: Data integrity violation - {e}"
    if isinstance(e, pyodbc.OperationalError):
        return f"Error: Database connection issue - {e}"
    if isinstance(e, pyodbc.DataError):
        return f"Error: Invalid data - {e}"
    return f"Error: Unexpected database error - {type(e).__name__}: {e}"
