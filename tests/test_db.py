"""Tests for the database module."""

import pyodbc
import pytest

from mcp_server_azure_sql.db import (
    execute_query,
    handle_db_error,
)


class TestGetConnectionString:
    def test_builds_connection_string(self, monkeypatch):
        monkeypatch.setenv("AZURE_SQL_SERVER", "myserver.database.windows.net")
        monkeypatch.setenv("AZURE_SQL_DATABASE", "mydb")
        monkeypatch.setenv("AZURE_SQL_USERNAME", "admin")
        monkeypatch.setenv("AZURE_SQL_PASSWORD", "secret")
        monkeypatch.setenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")

        # Need to reload the module to pick up env changes
        import importlib

        import mcp_server_azure_sql.db as db_mod

        importlib.reload(db_mod)
        cs = db_mod.get_connection_string()

        assert "myserver.database.windows.net" in cs
        assert "mydb" in cs
        assert "admin" in cs
        assert "Encrypt=yes" in cs
        assert "TrustServerCertificate=no" in cs


class TestValidateConfig:
    def test_raises_on_missing_server(self, monkeypatch):
        monkeypatch.setenv("AZURE_SQL_SERVER", "")
        import importlib

        import mcp_server_azure_sql.db as db_mod

        importlib.reload(db_mod)
        with pytest.raises(RuntimeError, match="Missing required"):
            db_mod.validate_config()

    def test_passes_when_configured(self):
        # env vars set by autouse fixture
        import importlib

        import mcp_server_azure_sql.db as db_mod

        importlib.reload(db_mod)
        db_mod.validate_config()  # should not raise


class TestExecuteQuery:
    def test_select_returns_dicts(self, mock_connection):
        conn, cursor = mock_connection
        cursor.description = [("id",), ("name",)]
        cursor.fetchall.return_value = [(1, "Alice"), (2, "Bob")]

        results = execute_query("SELECT id, name FROM users", get_connection=lambda: conn)

        assert results == [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]
        cursor.execute.assert_called_once_with("SELECT id, name FROM users")
        cursor.close.assert_called_once()

    def test_select_with_params(self, mock_connection):
        conn, cursor = mock_connection
        cursor.description = [("id",)]
        cursor.fetchall.return_value = [(1,)]

        results = execute_query(
            "SELECT id FROM users WHERE name = ?",
            ("Alice",),
            get_connection=lambda: conn,
        )

        cursor.execute.assert_called_once_with("SELECT id FROM users WHERE name = ?", ("Alice",))
        assert results == [{"id": 1}]

    def test_dml_returns_rows_affected(self, mock_connection):
        conn, cursor = mock_connection
        cursor.description = None
        cursor.rowcount = 3

        results = execute_query("DELETE FROM users WHERE active = 0", get_connection=lambda: conn)

        assert results == [{"rows_affected": 3}]
        conn.commit.assert_called_once()

    def test_rollback_on_error(self, mock_connection):
        conn, cursor = mock_connection
        cursor.execute.side_effect = pyodbc.ProgrammingError("syntax error")

        with pytest.raises(pyodbc.ProgrammingError):
            execute_query("INVALID SQL", get_connection=lambda: conn)

        conn.rollback.assert_called_once()
        cursor.close.assert_called_once()

    def test_empty_select_result(self, mock_connection):
        conn, cursor = mock_connection
        cursor.description = [("id",)]
        cursor.fetchall.return_value = []

        results = execute_query("SELECT id FROM users WHERE 1=0", get_connection=lambda: conn)

        assert results == []


class TestHandleDbError:
    def test_programming_error(self):
        msg = handle_db_error(pyodbc.ProgrammingError("bad sql"))
        assert "SQL syntax error" in msg

    def test_integrity_error(self):
        msg = handle_db_error(pyodbc.IntegrityError("duplicate key"))
        assert "Data integrity violation" in msg

    def test_operational_error(self):
        msg = handle_db_error(pyodbc.OperationalError("timeout"))
        assert "Database connection issue" in msg

    def test_data_error(self):
        msg = handle_db_error(pyodbc.DataError("overflow"))
        assert "Invalid data" in msg

    def test_unknown_error(self):
        msg = handle_db_error(RuntimeError("something else"))
        assert "Unexpected database error" in msg
        assert "RuntimeError" in msg
