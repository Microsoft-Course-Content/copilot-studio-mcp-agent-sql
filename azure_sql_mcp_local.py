#!/usr/bin/env python3
"""
Azure SQL Database MCP Server (Local / stdio Version)

This version uses stdio transport for local testing with MCP Inspector
or other local MCP clients. For deployment to Copilot Studio, use
azure_sql_mcp.py instead (which uses HTTP transport).

Usage:
    # Direct run (stdio)
    python azure_sql_mcp_local.py

    # With MCP Inspector
    npx @modelcontextprotocol/inspector python azure_sql_mcp_local.py
"""

import os
import json
import logging
from typing import Optional, List, Dict, Any
from enum import Enum
from contextlib import asynccontextmanager

from dotenv import load_dotenv

import pyodbc
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, field_validator, ConfigDict

load_dotenv()  # Load environment variables from .env file


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Database configuration from environment variables
DB_SERVER = os.getenv("AZURE_SQL_SERVER", "")
DB_NAME = os.getenv("AZURE_SQL_DATABASE", "")
DB_USERNAME = os.getenv("AZURE_SQL_USERNAME", "")
DB_PASSWORD = os.getenv("AZURE_SQL_PASSWORD", "")
DB_DRIVER = os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server")

# Single connection (safe for stdio - single client)
_db_connection = None


def get_connection_string() -> str:
    """Build Azure SQL connection string."""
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


def get_db_connection():
    """Get or create database connection."""
    global _db_connection
    if _db_connection is None or not _db_connection:
        try:
            connection_string = get_connection_string()
            _db_connection = pyodbc.connect(connection_string)
            logger.info("Database connection established")
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            raise
    return _db_connection


def execute_query(query: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
    """Execute a SQL query and return results as list of dictionaries."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        
        if cursor.description:
            columns = [column[0] for column in cursor.description]
            results = []
            for row in cursor.fetchall():
                results.append(dict(zip(columns, row)))
            return results
        else:
            conn.commit()
            return [{"rows_affected": cursor.rowcount}]
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        cursor.close()


def _handle_db_error(e: Exception) -> str:
    """Consistent error formatting for database operations."""
    if isinstance(e, pyodbc.ProgrammingError):
        return f"Error: SQL syntax error - {str(e)}"
    elif isinstance(e, pyodbc.IntegrityError):
        return f"Error: Data integrity violation - {str(e)}"
    elif isinstance(e, pyodbc.OperationalError):
        return f"Error: Database connection issue - {str(e)}"
    elif isinstance(e, pyodbc.DataError):
        return f"Error: Invalid data - {str(e)}"
    return f"Error: Unexpected database error - {type(e).__name__}: {str(e)}"


@asynccontextmanager
async def app_lifespan(app):
    """Manage database connection lifecycle."""
    logger.info("Initializing Azure SQL MCP server (local/stdio mode)...")
    
    try:
        get_db_connection()
        logger.info("Database connection verified")
    except Exception as e:
        logger.error(f"Failed to initialize database connection: {e}")
        raise
    
    yield {}
    
    global _db_connection
    if _db_connection:
        _db_connection.close()
        logger.info("Database connection closed")


mcp = FastMCP("azure_sql_mcp", lifespan=app_lifespan)


# ============================================================================
# Pydantic Models (same as deployment version)
# ============================================================================

class ResponseFormat(str, Enum):
    MARKDOWN = "markdown"
    JSON = "json"

class QueryInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra='forbid')
    query: str = Field(..., description="SQL query to execute", min_length=1)
    params: Optional[List[Any]] = Field(default=None, description="Optional query parameters")
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)
    
    @field_validator('query')
    @classmethod
    def validate_query(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Query cannot be empty")
        if ';' in v.strip()[:-1]:
            raise ValueError("Multiple statements not allowed for security reasons")
        return v.strip()

class TableInfoInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra='forbid')
    table_name: Optional[str] = Field(default=None, description="Specific table name")
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)

class TableDataInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra='forbid')
    table_name: str = Field(..., description="Table name", min_length=1)
    limit: int = Field(default=100, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)

class ColumnInfoInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra='forbid')
    table_name: str = Field(..., description="Table name", min_length=1)
    response_format: ResponseFormat = Field(default=ResponseFormat.MARKDOWN)


# ============================================================================
# Tools (identical to deployment version)
# ============================================================================

@mcp.tool(name="azure_sql_execute_query", annotations={"title": "Execute SQL Query", "readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True})
async def execute_sql_query(params: QueryInput) -> str:
    """Execute a SQL query on the Azure SQL database."""
    try:
        query_params = tuple(params.params) if params.params else None
        results = execute_query(params.query, query_params)
        if params.response_format == ResponseFormat.JSON:
            return json.dumps(results, indent=2, default=str)
        if not results:
            return "**Query executed successfully**\n\nNo results returned."
        if "rows_affected" in results[0]:
            return f"**Query executed successfully**\n\nRows affected: {results[0]['rows_affected']}"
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
        return _handle_db_error(e)


@mcp.tool(name="azure_sql_list_tables", annotations={"title": "List Database Tables", "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def list_tables(params: TableInfoInput) -> str:
    """List all tables in the database or get info about a specific table."""
    try:
        if params.table_name:
            query = "SELECT t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE, p.rows as ROW_COUNT FROM INFORMATION_SCHEMA.TABLES t LEFT JOIN sys.partitions p ON OBJECT_ID(t.TABLE_SCHEMA + '.' + t.TABLE_NAME) = p.object_id WHERE t.TABLE_NAME = ? AND (p.index_id IN (0,1) OR p.index_id IS NULL)"
            results = execute_query(query, (params.table_name,))
        else:
            query = "SELECT t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE, SUM(p.rows) as ROW_COUNT FROM INFORMATION_SCHEMA.TABLES t LEFT JOIN sys.partitions p ON OBJECT_ID(t.TABLE_SCHEMA + '.' + t.TABLE_NAME) = p.object_id WHERE t.TABLE_TYPE = 'BASE TABLE' AND (p.index_id IN (0,1) OR p.index_id IS NULL) GROUP BY t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE ORDER BY t.TABLE_NAME"
            results = execute_query(query)
        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"tables": results}, indent=2, default=str)
        if not results:
            return f"**Table not found:** {params.table_name}" if params.table_name else "**No tables found**"
        output = [f"**Database Tables** ({len(results)} tables)\n"]
        for table in results:
            output.append(f"### {table.get('TABLE_SCHEMA', 'dbo')}.{table.get('TABLE_NAME', '')}")
            output.append(f"- Type: {table.get('TABLE_TYPE', 'TABLE')}")
            output.append(f"- Rows: {(table.get('ROW_COUNT', 0) or 0):,}")
            output.append("")
        return "\n".join(output)
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(name="azure_sql_get_table_schema", annotations={"title": "Get Table Schema", "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def get_table_schema(params: ColumnInfoInput) -> str:
    """Get detailed schema information for a table."""
    try:
        query = """
            SELECT c.COLUMN_NAME, c.DATA_TYPE, c.CHARACTER_MAXIMUM_LENGTH, c.NUMERIC_PRECISION,
                c.NUMERIC_SCALE, c.IS_NULLABLE, c.COLUMN_DEFAULT,
                CASE WHEN pk.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END as IS_PRIMARY_KEY
            FROM INFORMATION_SCHEMA.COLUMNS c
            LEFT JOIN (SELECT ku.TABLE_SCHEMA, ku.TABLE_NAME, ku.COLUMN_NAME
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc
                INNER JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS ku
                    ON tc.CONSTRAINT_TYPE = 'PRIMARY KEY' AND tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME
            ) pk ON c.TABLE_SCHEMA = pk.TABLE_SCHEMA AND c.TABLE_NAME = pk.TABLE_NAME AND c.COLUMN_NAME = pk.COLUMN_NAME
            WHERE c.TABLE_NAME = ? ORDER BY c.ORDINAL_POSITION
        """
        results = execute_query(query, (params.table_name,))
        if not results:
            return f"**Error:** Table '{params.table_name}' not found"
        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"table_name": params.table_name, "columns": results}, indent=2, default=str)
        output = [f"# Schema: {params.table_name}\n", f"**Columns:** {len(results)}\n"]
        output.append("| Column | Type | Nullable | Default | Primary Key |")
        output.append("|--------|------|----------|---------|-------------|")
        for col in results:
            dt = col['DATA_TYPE']
            if col['CHARACTER_MAXIMUM_LENGTH']:
                dt += f"({col['CHARACTER_MAXIMUM_LENGTH']})"
            elif col['NUMERIC_PRECISION']:
                dt += f"({col['NUMERIC_PRECISION']},{col['NUMERIC_SCALE']})" if col['NUMERIC_SCALE'] else f"({col['NUMERIC_PRECISION']})"
            output.append(f"| {col['COLUMN_NAME']} | {dt} | {col['IS_NULLABLE']} | {col['COLUMN_DEFAULT'] or '-'} | {'✓' if col['IS_PRIMARY_KEY'] else ''} |")
        return "\n".join(output)
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(name="azure_sql_get_table_data", annotations={"title": "Get Table Data", "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def get_table_data(params: TableDataInput) -> str:
    """Retrieve data from a table with pagination support."""
    try:
        count_result = execute_query(f"SELECT COUNT(*) as total FROM [{params.table_name}]")
        total_rows = count_result[0]['total'] if count_result else 0
        query = f"SELECT * FROM [{params.table_name}] ORDER BY (SELECT NULL) OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
        results = execute_query(query, (params.offset, params.limit))
        has_more = (params.offset + len(results)) < total_rows
        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"table_name": params.table_name, "rows": results, "count": len(results), "total": total_rows, "offset": params.offset, "has_more": has_more, "next_offset": params.offset + len(results) if has_more else None}, indent=2, default=str)
        output = [f"# Data from {params.table_name}\n", f"**Showing:** {len(results)} rows (offset: {params.offset}, total: {total_rows:,})"]
        if has_more:
            output.append(f"**More data available** - use offset {params.offset + len(results)} to continue")
        output.append("")
        if not results:
            output.append("*No data found*")
            return "\n".join(output)
        headers = list(results[0].keys())
        output.append("| " + " | ".join(headers) + " |")
        output.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for row in results:
            output.append("| " + " | ".join([str(row.get(h, "")) for h in headers]) + " |")
        return "\n".join(output)
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(name="azure_sql_get_database_info", annotations={"title": "Get Database Information", "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def get_database_info(response_format: ResponseFormat = ResponseFormat.MARKDOWN) -> str:
    """Get general information about the Azure SQL database."""
    try:
        result = execute_query("""
            SELECT DB_NAME() as database_name, @@VERSION as server_version,
                (SELECT create_date FROM sys.databases WHERE name = DB_NAME()) as create_date,
                (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE') as tables_count,
                (SELECT COUNT(*) FROM INFORMATION_SCHEMA.VIEWS) as views_count,
                (SELECT COUNT(*) FROM INFORMATION_SCHEMA.ROUTINES WHERE ROUTINE_TYPE = 'PROCEDURE') as procedures_count
        """)
        if not result:
            return "**Error:** Could not retrieve database information"
        info = result[0]
        if response_format == ResponseFormat.JSON:
            return json.dumps(info, indent=2, default=str)
        output = ["# Azure SQL Database Information\n"]
        output.append(f"**Database Name:** {info.get('database_name', 'N/A')}")
        output.append(f"**Created:** {info.get('create_date', 'N/A')}")
        output.append(f"\n## Server")
        output.append(f"**Version:** {info.get('server_version', '').split(chr(10))[0]}")
        output.append(f"\n## Objects")
        output.append(f"- **Tables:** {info.get('tables_count', 0)}")
        output.append(f"- **Views:** {info.get('views_count', 0)}")
        output.append(f"- **Stored Procedures:** {info.get('procedures_count', 0)}")
        return "\n".join(output)
    except Exception as e:
        return _handle_db_error(e)


# ============================================================================
# Server Entry Point - stdio for local testing
# ============================================================================

if __name__ == "__main__":
    logger.info("Starting Azure SQL MCP server (local stdio mode)")
    logger.info("Use azure_sql_mcp.py for HTTP deployment to Copilot Studio")
    mcp.run()
