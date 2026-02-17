"""Shared fixtures for Azure SQL MCP Server tests."""

from unittest.mock import MagicMock

import pytest


@pytest.fixture(autouse=True)
def _set_env_vars(monkeypatch):
    """Ensure required environment variables are set for every test."""
    monkeypatch.setenv("AZURE_SQL_SERVER", "test-server.database.windows.net")
    monkeypatch.setenv("AZURE_SQL_DATABASE", "testdb")
    monkeypatch.setenv("AZURE_SQL_USERNAME", "testuser")
    monkeypatch.setenv("AZURE_SQL_PASSWORD", "testpassword")
    monkeypatch.setenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")


@pytest.fixture
def mock_connection():
    """Return a mock pyodbc connection with a mock cursor."""
    conn = MagicMock()
    cursor = MagicMock()
    conn.cursor.return_value = cursor
    return conn, cursor
