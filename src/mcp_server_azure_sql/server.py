"""Core MCP server with Azure SQL tools.

This module defines the MCP tools and can be started in either *stdio*
(local testing / MCP Inspector) or *streamable-http* (deployment) mode.
"""

import json
import logging
import os
from collections.abc import Callable
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP

from .db import (
    close_all_pooled,
    close_single_connection,
    execute_query,
    get_pooled_connection,
    get_single_connection,
    handle_db_error,
    validate_config,
)
from .models import (
    ColumnInfoInput,
    QueryInput,
    ResponseFormat,
    TableDataInput,
    TableInfoInput,
)

logger = logging.getLogger(__name__)


def create_server(
    *,
    get_connection: Callable = get_pooled_connection,
    cleanup: Callable = close_all_pooled,
) -> FastMCP:
    """Create and configure the MCP server with all Azure SQL tools.

    Args:
        get_connection: Callable returning a ``pyodbc.Connection``.
        cleanup: Callable to close connections on shutdown.
    """

    @asynccontextmanager
    async def app_lifespan(app):
        logger.info("Initializing Azure SQL MCP server...")
        validate_config()
        try:
            get_connection()
            logger.info("Database connection verified")
        except Exception as e:
            logger.error("Failed to initialize database connection: %s", e)
            raise
        yield {}
        cleanup()

    mcp = FastMCP("azure-sql", lifespan=app_lifespan)

    def _run_query(query, params=None):
        return execute_query(query, params, get_connection=get_connection)

    # ------------------------------------------------------------------
    # Tool: execute query
    # ------------------------------------------------------------------
    @mcp.tool(
        name="azure_sql_execute_query",
        annotations={
            "title": "Execute SQL Query",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def execute_sql_query(params: QueryInput) -> str:
        """Execute a SQL query on the Azure SQL database.

        Supports SELECT, INSERT, UPDATE, DELETE, and other SQL statements.
        Use parameterized queries (``?`` placeholders) to prevent SQL injection.

        Examples:
            {"query": "SELECT * FROM customers WHERE city = ?", "params": ["Seattle"]}
            {"query": "SELECT COUNT(*) as total FROM orders"}
        """
        try:
            query_params = tuple(params.params) if params.params else None
            results = _run_query(params.query, query_params)

            if params.response_format == ResponseFormat.JSON:
                return json.dumps(results, indent=2, default=str)

            if not results:
                return "**Query executed successfully**\n\nNo results returned."

            if "rows_affected" in results[0]:
                return (
                    "**Query executed successfully**\n\n"
                    f"Rows affected: {results[0]['rows_affected']}"
                )

            output = [f"**Query Results** ({len(results)} rows)\n"]
            headers = list(results[0].keys())
            output.append("| " + " | ".join(headers) + " |")
            output.append("| " + " | ".join(["---"] * len(headers)) + " |")
            for row in results[:50]:
                values = [str(row.get(h, "")) for h in headers]
                output.append("| " + " | ".join(values) + " |")
            if len(results) > 50:
                output.append(f"\n*Showing first 50 of {len(results)} rows*")
            return "\n".join(output)
        except Exception as e:
            return handle_db_error(e)

    # ------------------------------------------------------------------
    # Tool: list tables
    # ------------------------------------------------------------------
    @mcp.tool(
        name="azure_sql_list_tables",
        annotations={
            "title": "List Database Tables",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def list_tables(params: TableInfoInput) -> str:
        """List all tables in the database or get info about a specific table.

        Returns table names, schemas, and row counts.
        """
        try:
            if params.table_name:
                query = (
                    "SELECT t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE, "
                    "p.rows as ROW_COUNT "
                    "FROM INFORMATION_SCHEMA.TABLES t "
                    "LEFT JOIN sys.partitions p "
                    "ON OBJECT_ID(t.TABLE_SCHEMA + '.' + t.TABLE_NAME) = p.object_id "
                    "WHERE t.TABLE_NAME = ? AND (p.index_id IN (0,1) OR p.index_id IS NULL)"
                )
                results = _run_query(query, (params.table_name,))
            else:
                query = (
                    "SELECT t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE, "
                    "SUM(p.rows) as ROW_COUNT "
                    "FROM INFORMATION_SCHEMA.TABLES t "
                    "LEFT JOIN sys.partitions p "
                    "ON OBJECT_ID(t.TABLE_SCHEMA + '.' + t.TABLE_NAME) = p.object_id "
                    "WHERE t.TABLE_TYPE = 'BASE TABLE' "
                    "AND (p.index_id IN (0,1) OR p.index_id IS NULL) "
                    "GROUP BY t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE "
                    "ORDER BY t.TABLE_NAME"
                )
                results = _run_query(query)

            if params.response_format == ResponseFormat.JSON:
                return json.dumps({"tables": results}, indent=2, default=str)

            if not results:
                if params.table_name:
                    return f"**Table not found:** {params.table_name}"
                return "**No tables found in database**"

            output = [f"**Database Tables** ({len(results)} tables)\n"]
            for table in results:
                schema = table.get("TABLE_SCHEMA", "dbo")
                name = table.get("TABLE_NAME", "")
                row_count = table.get("ROW_COUNT", 0) or 0
                table_type = table.get("TABLE_TYPE", "TABLE")
                output.append(f"### {schema}.{name}")
                output.append(f"- Type: {table_type}")
                output.append(f"- Rows: {row_count:,}")
                output.append("")
            return "\n".join(output)
        except Exception as e:
            return handle_db_error(e)

    # ------------------------------------------------------------------
    # Tool: get table schema
    # ------------------------------------------------------------------
    @mcp.tool(
        name="azure_sql_get_table_schema",
        annotations={
            "title": "Get Table Schema",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def get_table_schema(params: ColumnInfoInput) -> str:
        """Get detailed schema information for a table.

        Returns column names, data types, nullable status, defaults,
        and primary key indicators.
        """
        try:
            query = (
                "SELECT c.COLUMN_NAME, c.DATA_TYPE, c.CHARACTER_MAXIMUM_LENGTH, "
                "c.NUMERIC_PRECISION, c.NUMERIC_SCALE, c.IS_NULLABLE, "
                "c.COLUMN_DEFAULT, "
                "CASE WHEN pk.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END as IS_PRIMARY_KEY "
                "FROM INFORMATION_SCHEMA.COLUMNS c "
                "LEFT JOIN ("
                "  SELECT ku.TABLE_SCHEMA, ku.TABLE_NAME, ku.COLUMN_NAME "
                "  FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc "
                "  INNER JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS ku "
                "    ON tc.CONSTRAINT_TYPE = 'PRIMARY KEY' "
                "    AND tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME"
                ") pk ON c.TABLE_SCHEMA = pk.TABLE_SCHEMA "
                "AND c.TABLE_NAME = pk.TABLE_NAME "
                "AND c.COLUMN_NAME = pk.COLUMN_NAME "
                "WHERE c.TABLE_NAME = ? "
                "ORDER BY c.ORDINAL_POSITION"
            )
            results = _run_query(query, (params.table_name,))

            if not results:
                return f"**Error:** Table '{params.table_name}' not found"

            if params.response_format == ResponseFormat.JSON:
                return json.dumps(
                    {"table_name": params.table_name, "columns": results},
                    indent=2,
                    default=str,
                )

            output = [f"# Schema: {params.table_name}\n"]
            output.append(f"**Columns:** {len(results)}\n")
            output.append("| Column | Type | Nullable | Default | Primary Key |")
            output.append("|--------|------|----------|---------|-------------|")
            for col in results:
                dt = col["DATA_TYPE"]
                if col["CHARACTER_MAXIMUM_LENGTH"]:
                    dt += f"({col['CHARACTER_MAXIMUM_LENGTH']})"
                elif col["NUMERIC_PRECISION"]:
                    if col["NUMERIC_SCALE"]:
                        dt += f"({col['NUMERIC_PRECISION']},{col['NUMERIC_SCALE']})"
                    else:
                        dt += f"({col['NUMERIC_PRECISION']})"
                output.append(
                    f"| {col['COLUMN_NAME']} | {dt} | {col['IS_NULLABLE']} "
                    f"| {col['COLUMN_DEFAULT'] or '-'} "
                    f"| {'Y' if col['IS_PRIMARY_KEY'] else ''} |"
                )
            return "\n".join(output)
        except Exception as e:
            return handle_db_error(e)

    # ------------------------------------------------------------------
    # Tool: get table data
    # ------------------------------------------------------------------
    @mcp.tool(
        name="azure_sql_get_table_data",
        annotations={
            "title": "Get Table Data",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def get_table_data(params: TableDataInput) -> str:
        """Retrieve data from a table with pagination support.

        Use ``limit`` and ``offset`` to page through large tables.
        """
        try:
            count_query = f"SELECT COUNT(*) as total FROM [{params.table_name}]"
            count_result = _run_query(count_query)
            total_rows = count_result[0]["total"] if count_result else 0

            query = (
                f"SELECT * FROM [{params.table_name}] "
                "ORDER BY (SELECT NULL) "
                "OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
            )
            results = _run_query(query, (params.offset, params.limit))
            has_more = (params.offset + len(results)) < total_rows

            if params.response_format == ResponseFormat.JSON:
                return json.dumps(
                    {
                        "table_name": params.table_name,
                        "rows": results,
                        "count": len(results),
                        "total": total_rows,
                        "offset": params.offset,
                        "has_more": has_more,
                        "next_offset": (params.offset + len(results) if has_more else None),
                    },
                    indent=2,
                    default=str,
                )

            output = [f"# Data from {params.table_name}\n"]
            output.append(
                f"**Showing:** {len(results)} rows (offset: {params.offset}, total: {total_rows:,})"
            )
            if has_more:
                output.append(
                    f"**More data available** - use offset "
                    f"{params.offset + len(results)} to continue"
                )
            output.append("")

            if not results:
                output.append("*No data found*")
                return "\n".join(output)

            headers = list(results[0].keys())
            output.append("| " + " | ".join(headers) + " |")
            output.append("| " + " | ".join(["---"] * len(headers)) + " |")
            for row in results:
                values = [str(row.get(h, "")) for h in headers]
                output.append("| " + " | ".join(values) + " |")
            return "\n".join(output)
        except Exception as e:
            return handle_db_error(e)

    # ------------------------------------------------------------------
    # Tool: get database info
    # ------------------------------------------------------------------
    @mcp.tool(
        name="azure_sql_get_database_info",
        annotations={
            "title": "Get Database Information",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def get_database_info(
        response_format: ResponseFormat = ResponseFormat.MARKDOWN,
    ) -> str:
        """Get general information about the Azure SQL database.

        Returns database name, SQL Server version, creation date,
        and object counts (tables, views, stored procedures).
        """
        try:
            info_query = (
                "SELECT DB_NAME() as database_name, "
                "@@VERSION as server_version, "
                "(SELECT create_date FROM sys.databases WHERE name = DB_NAME()) as create_date, "
                "(SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES "
                "WHERE TABLE_TYPE = 'BASE TABLE') as tables_count, "
                "(SELECT COUNT(*) FROM INFORMATION_SCHEMA.VIEWS) as views_count, "
                "(SELECT COUNT(*) FROM INFORMATION_SCHEMA.ROUTINES "
                "WHERE ROUTINE_TYPE = 'PROCEDURE') as procedures_count"
            )
            result = _run_query(info_query)

            if not result:
                return "**Error:** Could not retrieve database information"

            info = result[0]

            if response_format == ResponseFormat.JSON:
                return json.dumps(info, indent=2, default=str)

            version = info.get("server_version", "").split("\n")[0]
            output = [
                "# Azure SQL Database Information\n",
                f"**Database Name:** {info.get('database_name', 'N/A')}",
                f"**Created:** {info.get('create_date', 'N/A')}",
                "\n## Server",
                f"**Version:** {version}",
                "\n## Objects",
                f"- **Tables:** {info.get('tables_count', 0)}",
                f"- **Views:** {info.get('views_count', 0)}",
                f"- **Stored Procedures:** {info.get('procedures_count', 0)}",
            ]
            return "\n".join(output)
        except Exception as e:
            return handle_db_error(e)

    return mcp


def run_stdio() -> None:
    """Start the server with stdio transport (for local testing / MCP Inspector)."""
    logging.basicConfig(level=logging.INFO)
    logger.info("Starting Azure SQL MCP server (stdio mode)")
    mcp = create_server(
        get_connection=get_single_connection,
        cleanup=close_single_connection,
    )
    mcp.run()


def run_http() -> None:
    """Start the server with streamable-HTTP transport (for deployment)."""
    logging.basicConfig(level=logging.INFO)
    port = int(os.getenv("PORT", "8000"))
    api_key = os.getenv("MCP_API_KEY", "")

    logger.info("Starting Azure SQL MCP server on 0.0.0.0:%s (streamable HTTP)", port)
    logger.info("Database: %s/%s", os.getenv("AZURE_SQL_SERVER"), os.getenv("AZURE_SQL_DATABASE"))

    if not api_key:
        logger.warning(
            "MCP_API_KEY is not set. The server is running WITHOUT authentication. "
            "Set MCP_API_KEY environment variable for production deployments."
        )

    mcp = create_server(
        get_connection=get_pooled_connection,
        cleanup=close_all_pooled,
    )
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
