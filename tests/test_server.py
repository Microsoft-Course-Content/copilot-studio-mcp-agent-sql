"""Tests for MCP server tool functions."""

import json
from unittest.mock import MagicMock, patch

import pyodbc
import pytest

from mcp_server_azure_sql.models import (
    ColumnInfoInput,
    QueryInput,
    ResponseFormat,
    TableDataInput,
    TableInfoInput,
)
from mcp_server_azure_sql.server import create_server


@pytest.fixture
def mock_conn():
    """Create a mock connection and cursor."""
    conn = MagicMock()
    cursor = MagicMock()
    conn.cursor.return_value = cursor
    return conn, cursor


@pytest.fixture
def mcp_server(mock_conn):
    """Create an MCP server wired to a mock connection."""
    conn, _ = mock_conn

    with patch("mcp_server_azure_sql.server.validate_config"):
        server = create_server(
            get_connection=lambda: conn,
            cleanup=lambda: None,
        )
    return server


def _get_tool_fn(mcp_server, tool_name: str):
    """Extract a registered tool function by name."""
    for tool in mcp_server._tool_manager._tools.values():
        if tool.name == tool_name:
            return tool.fn
    raise KeyError(f"Tool {tool_name!r} not found")


class TestExecuteQueryTool:
    @pytest.mark.asyncio
    async def test_select_markdown(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("id",), ("name",)]
        cursor.fetchall.return_value = [(1, "Alice"), (2, "Bob")]

        fn = _get_tool_fn(mcp_server, "azure_sql_execute_query")
        result = await fn(QueryInput(query="SELECT id, name FROM users"))

        assert "Query Results" in result
        assert "2 rows" in result
        assert "Alice" in result
        assert "Bob" in result

    @pytest.mark.asyncio
    async def test_select_json(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("id",)]
        cursor.fetchall.return_value = [(42,)]

        fn = _get_tool_fn(mcp_server, "azure_sql_execute_query")
        result = await fn(QueryInput(query="SELECT 42 as id", response_format=ResponseFormat.JSON))

        parsed = json.loads(result)
        assert parsed == [{"id": 42}]

    @pytest.mark.asyncio
    async def test_dml_result(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = None
        cursor.rowcount = 5

        fn = _get_tool_fn(mcp_server, "azure_sql_execute_query")
        result = await fn(QueryInput(query="UPDATE users SET active=1"))

        assert "Rows affected: 5" in result

    @pytest.mark.asyncio
    async def test_error_handling(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.execute.side_effect = pyodbc.ProgrammingError("bad sql")

        fn = _get_tool_fn(mcp_server, "azure_sql_execute_query")
        result = await fn(QueryInput(query="INVALID SQL"))

        assert "Error: SQL syntax error" in result

    @pytest.mark.asyncio
    async def test_truncation_at_50_rows(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("id",)]
        cursor.fetchall.return_value = [(i,) for i in range(100)]

        fn = _get_tool_fn(mcp_server, "azure_sql_execute_query")
        result = await fn(QueryInput(query="SELECT id FROM big_table"))

        assert "Showing first 50 of 100 rows" in result


class TestListTablesTool:
    @pytest.mark.asyncio
    async def test_list_all_tables(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("TABLE_SCHEMA",), ("TABLE_NAME",), ("TABLE_TYPE",), ("ROW_COUNT",)]
        cursor.fetchall.return_value = [
            ("dbo", "customers", "BASE TABLE", 500),
            ("dbo", "orders", "BASE TABLE", 1200),
        ]

        fn = _get_tool_fn(mcp_server, "azure_sql_list_tables")
        result = await fn(TableInfoInput())

        assert "2 tables" in result
        assert "customers" in result
        assert "orders" in result

    @pytest.mark.asyncio
    async def test_specific_table(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("TABLE_SCHEMA",), ("TABLE_NAME",), ("TABLE_TYPE",), ("ROW_COUNT",)]
        cursor.fetchall.return_value = [("dbo", "customers", "BASE TABLE", 500)]

        fn = _get_tool_fn(mcp_server, "azure_sql_list_tables")
        result = await fn(TableInfoInput(table_name="customers"))

        assert "customers" in result

    @pytest.mark.asyncio
    async def test_table_not_found(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("TABLE_SCHEMA",), ("TABLE_NAME",), ("TABLE_TYPE",), ("ROW_COUNT",)]
        cursor.fetchall.return_value = []

        fn = _get_tool_fn(mcp_server, "azure_sql_list_tables")
        result = await fn(TableInfoInput(table_name="nonexistent"))

        assert "Table not found" in result


class TestGetTableSchemaTool:
    @pytest.mark.asyncio
    async def test_schema_markdown(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [
            ("COLUMN_NAME",),
            ("DATA_TYPE",),
            ("CHARACTER_MAXIMUM_LENGTH",),
            ("NUMERIC_PRECISION",),
            ("NUMERIC_SCALE",),
            ("IS_NULLABLE",),
            ("COLUMN_DEFAULT",),
            ("IS_PRIMARY_KEY",),
        ]
        cursor.fetchall.return_value = [
            ("id", "int", None, 10, 0, "NO", None, 1),
            ("name", "nvarchar", 255, None, None, "YES", None, 0),
        ]

        fn = _get_tool_fn(mcp_server, "azure_sql_get_table_schema")
        result = await fn(ColumnInfoInput(table_name="customers"))

        assert "Schema: customers" in result
        assert "2" in result  # 2 columns
        assert "id" in result
        assert "name" in result

    @pytest.mark.asyncio
    async def test_table_not_found(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [("COLUMN_NAME",)]
        cursor.fetchall.return_value = []

        fn = _get_tool_fn(mcp_server, "azure_sql_get_table_schema")
        result = await fn(ColumnInfoInput(table_name="nonexistent"))

        assert "not found" in result


class TestGetTableDataTool:
    @pytest.mark.asyncio
    async def test_paginated_data(self, mcp_server, mock_conn):
        conn, cursor = mock_conn

        # First call: COUNT query
        # Second call: SELECT with OFFSET/FETCH
        call_count = [0]

        def mock_execute(query, params=None):
            call_count[0] += 1
            if call_count[0] == 1:
                cursor.description = [("total",)]
                cursor.fetchall.return_value = [(50,)]
            else:
                cursor.description = [("id",), ("name",)]
                cursor.fetchall.return_value = [(1, "Alice"), (2, "Bob")]

        cursor.execute = mock_execute

        fn = _get_tool_fn(mcp_server, "azure_sql_get_table_data")
        result = await fn(TableDataInput(table_name="customers", limit=2, offset=0))

        assert "Data from customers" in result
        assert "Alice" in result

    @pytest.mark.asyncio
    async def test_json_format(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        call_count = [0]

        def mock_execute(query, params=None):
            call_count[0] += 1
            if call_count[0] == 1:
                cursor.description = [("total",)]
                cursor.fetchall.return_value = [(10,)]
            else:
                cursor.description = [("id",)]
                cursor.fetchall.return_value = [(1,)]

        cursor.execute = mock_execute

        fn = _get_tool_fn(mcp_server, "azure_sql_get_table_data")
        result = await fn(
            TableDataInput(table_name="t", limit=1, response_format=ResponseFormat.JSON)
        )

        parsed = json.loads(result)
        assert parsed["table_name"] == "t"
        assert parsed["total"] == 10
        assert parsed["has_more"] is True


class TestGetDatabaseInfoTool:
    @pytest.mark.asyncio
    async def test_markdown_output(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [
            ("database_name",),
            ("server_version",),
            ("create_date",),
            ("tables_count",),
            ("views_count",),
            ("procedures_count",),
        ]
        cursor.fetchall.return_value = [
            ("testdb", "Microsoft SQL Server 2019\nmore info", "2024-01-01", 15, 5, 3)
        ]

        fn = _get_tool_fn(mcp_server, "azure_sql_get_database_info")
        result = await fn()

        assert "testdb" in result
        assert "Tables:** 15" in result
        assert "Views:** 5" in result

    @pytest.mark.asyncio
    async def test_json_output(self, mcp_server, mock_conn):
        conn, cursor = mock_conn
        cursor.description = [
            ("database_name",),
            ("server_version",),
            ("create_date",),
            ("tables_count",),
            ("views_count",),
            ("procedures_count",),
        ]
        cursor.fetchall.return_value = [("testdb", "v2019", "2024-01-01", 10, 2, 1)]

        fn = _get_tool_fn(mcp_server, "azure_sql_get_database_info")
        result = await fn(response_format=ResponseFormat.JSON)

        parsed = json.loads(result)
        assert parsed["database_name"] == "testdb"
        assert parsed["tables_count"] == 10
