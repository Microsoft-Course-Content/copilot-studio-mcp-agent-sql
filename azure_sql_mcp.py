#!/usr/bin/env python3
"""
Azure SQL Database MCP Server (Deployment Version)

This server provides tools to interact with Azure SQL databases, including:
- Query execution
- Schema inspection
- Table data retrieval
- Database information

This version uses HTTP transport for deployment to Azure App Service,
Docker, or any hosting environment. For local stdio testing, use
azure_sql_mcp_local.py instead.
"""

import os
import json
import logging
import threading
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

# API Key for authentication (required for deployment)
API_KEY = os.getenv("MCP_API_KEY", "")


# ============================================================================
# Thread-safe Connection Pool
# ============================================================================

_connection_pool_lock = threading.Lock()
_connection_pool: Dict[int, pyodbc.Connection] = {}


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


def get_db_connection() -> pyodbc.Connection:
    """
    Get a database connection for the current thread.
    
    Uses thread-local connections to avoid race conditions
    when handling concurrent HTTP requests from Copilot Studio.
    """
    thread_id = threading.get_ident()
    
    with _connection_pool_lock:
        conn = _connection_pool.get(thread_id)
        
        # Check if connection exists and is still alive
        if conn is not None:
            try:
                conn.execute("SELECT 1")
                return conn
            except Exception:
                # Connection is dead, remove it
                try:
                    conn.close()
                except Exception:
                    pass
                del _connection_pool[thread_id]
        
        # Create new connection
        try:
            connection_string = get_connection_string()
            new_conn = pyodbc.connect(connection_string)
            _connection_pool[thread_id] = new_conn
            logger.info(f"Database connection established (thread {thread_id})")
            return new_conn
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            raise


def execute_query(query: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
    """
    Execute a SQL query and return results as list of dictionaries.
    
    Args:
        query: SQL query to execute
        params: Optional query parameters
        
    Returns:
        List of dictionaries representing rows
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        
        # For SELECT queries, fetch results
        if cursor.description:
            columns = [column[0] for column in cursor.description]
            results = []
            for row in cursor.fetchall():
                results.append(dict(zip(columns, row)))
            return results
        else:
            # For INSERT/UPDATE/DELETE, return affected rows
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


# Initialize MCP server with lifespan management
@asynccontextmanager
async def app_lifespan(app):
    """Manage database connection lifecycle."""
    logger.info("Initializing Azure SQL MCP server...")
    
    # Validate required configuration
    if not all([DB_SERVER, DB_NAME, DB_USERNAME, DB_PASSWORD]):
        logger.error("Missing required database configuration. Check environment variables.")
        raise RuntimeError(
            "Missing required environment variables: "
            "AZURE_SQL_SERVER, AZURE_SQL_DATABASE, AZURE_SQL_USERNAME, AZURE_SQL_PASSWORD"
        )
    
    # Test connection on startup
    try:
        get_db_connection()
        logger.info("Database connection verified")
    except Exception as e:
        logger.error(f"Failed to initialize database connection: {e}")
        raise
    
    yield {}
    
    # Cleanup all connections on shutdown
    with _connection_pool_lock:
        for thread_id, conn in _connection_pool.items():
            try:
                conn.close()
            except Exception:
                pass
        _connection_pool.clear()
        logger.info("All database connections closed")


mcp = FastMCP("azure_sql_mcp", lifespan=app_lifespan)


# ============================================================================
# Pydantic Models for Input Validation
# ============================================================================

class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class QueryInput(BaseModel):
    """Input model for executing SQL queries."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    query: str = Field(
        ..., 
        description="SQL query to execute (e.g., 'SELECT * FROM customers WHERE city = ?')",
        min_length=1
    )
    params: Optional[List[Any]] = Field(
        default=None,
        description="Optional query parameters for parameterized queries (e.g., ['New York'])"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable"
    )
    
    @field_validator('query')
    @classmethod
    def validate_query(cls, v: str) -> str:
        """Validate query is not empty."""
        if not v.strip():
            raise ValueError("Query cannot be empty")
        # Basic security check - prevent multiple statements
        if ';' in v.strip()[:-1]:  # Allow trailing semicolon
            raise ValueError("Multiple statements not allowed for security reasons")
        return v.strip()


class TableInfoInput(BaseModel):
    """Input model for table information queries."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    table_name: Optional[str] = Field(
        default=None,
        description="Specific table name to get info about (e.g., 'customers'). Leave empty to list all tables."
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable"
    )


class TableDataInput(BaseModel):
    """Input model for retrieving table data."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    table_name: str = Field(
        ...,
        description="Name of the table to retrieve data from (e.g., 'customers')",
        min_length=1
    )
    limit: int = Field(
        default=100,
        description="Maximum number of rows to return",
        ge=1,
        le=1000
    )
    offset: int = Field(
        default=0,
        description="Number of rows to skip for pagination",
        ge=0
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable"
    )


class ColumnInfoInput(BaseModel):
    """Input model for getting column information."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    table_name: str = Field(
        ...,
        description="Name of the table to get columns for (e.g., 'customers')",
        min_length=1
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable"
    )


# ============================================================================
# Tool Implementations
# ============================================================================

@mcp.tool(
    name="azure_sql_execute_query",
    annotations={
        "title": "Execute SQL Query",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True
    }
)
async def execute_sql_query(params: QueryInput) -> str:
    """
    Execute a SQL query on the Azure SQL database.
    
    This tool allows you to run SELECT, INSERT, UPDATE, DELETE, and other SQL statements.
    For SELECT queries, results are returned. For modification queries, the number of 
    affected rows is returned.
    
    Args:
        params (QueryInput): Query parameters containing:
            - query (str): SQL query to execute
            - params (Optional[List]): Query parameters for parameterized queries
            - response_format (str): Output format ('markdown' or 'json')
    
    Returns:
        str: Query results in the specified format
        
    Examples:
        - SELECT query: {"query": "SELECT * FROM customers WHERE city = ?", "params": ["Seattle"]}
        - INSERT query: {"query": "INSERT INTO customers (name, city) VALUES (?, ?)", "params": ["John Doe", "Seattle"]}
        - COUNT query: {"query": "SELECT COUNT(*) as total FROM orders"}
    """
    try:
        # Convert params list to tuple for pyodbc
        query_params = tuple(params.params) if params.params else None
        
        results = execute_query(params.query, query_params)
        
        if params.response_format == ResponseFormat.JSON:
            return json.dumps(results, indent=2, default=str)
        
        # Markdown format
        if not results:
            return "**Query executed successfully**\n\nNo results returned."
        
        # Check if it's a modification query
        if "rows_affected" in results[0]:
            return f"**Query executed successfully**\n\nRows affected: {results[0]['rows_affected']}"
        
        # Format SELECT results as markdown table
        if len(results) == 0:
            return "**Query executed successfully**\n\nNo rows returned."
        
        output = [f"**Query Results** ({len(results)} rows)\n"]
        
        # Create markdown table
        headers = list(results[0].keys())
        output.append("| " + " | ".join(headers) + " |")
        output.append("| " + " | ".join(["---"] * len(headers)) + " |")
        
        for row in results[:50]:  # Limit to first 50 rows in markdown
            values = [str(row.get(h, "")) for h in headers]
            output.append("| " + " | ".join(values) + " |")
        
        if len(results) > 50:
            output.append(f"\n*Showing first 50 of {len(results)} rows*")
        
        return "\n".join(output)
        
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(
    name="azure_sql_list_tables",
    annotations={
        "title": "List Database Tables",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def list_tables(params: TableInfoInput) -> str:
    """
    List all tables in the database or get detailed information about a specific table.
    
    This tool retrieves table information including table names, schemas, and row counts.
    If a specific table name is provided, it returns detailed information about that table.
    
    Args:
        params (TableInfoInput): Input parameters containing:
            - table_name (Optional[str]): Specific table to get info about
            - response_format (str): Output format ('markdown' or 'json')
    
    Returns:
        str: Table information in the specified format
        
    Schema (JSON format):
        {
            "tables": [
                {
                    "table_schema": "dbo",
                    "table_name": "customers",
                    "row_count": 1234
                }
            ]
        }
    """
    try:
        if params.table_name:
            # Get detailed info about specific table
            query = """
                SELECT 
                    t.TABLE_SCHEMA,
                    t.TABLE_NAME,
                    t.TABLE_TYPE,
                    p.rows as ROW_COUNT
                FROM INFORMATION_SCHEMA.TABLES t
                LEFT JOIN sys.partitions p ON OBJECT_ID(t.TABLE_SCHEMA + '.' + t.TABLE_NAME) = p.object_id
                WHERE t.TABLE_NAME = ? AND (p.index_id IN (0,1) OR p.index_id IS NULL)
            """
            results = execute_query(query, (params.table_name,))
        else:
            # List all tables
            query = """
                SELECT 
                    t.TABLE_SCHEMA,
                    t.TABLE_NAME,
                    t.TABLE_TYPE,
                    SUM(p.rows) as ROW_COUNT
                FROM INFORMATION_SCHEMA.TABLES t
                LEFT JOIN sys.partitions p ON OBJECT_ID(t.TABLE_SCHEMA + '.' + t.TABLE_NAME) = p.object_id
                WHERE t.TABLE_TYPE = 'BASE TABLE' AND (p.index_id IN (0,1) OR p.index_id IS NULL)
                GROUP BY t.TABLE_SCHEMA, t.TABLE_NAME, t.TABLE_TYPE
                ORDER BY t.TABLE_NAME
            """
            results = execute_query(query)
        
        if params.response_format == ResponseFormat.JSON:
            return json.dumps({"tables": results}, indent=2, default=str)
        
        # Markdown format
        if not results:
            if params.table_name:
                return f"**Table not found:** {params.table_name}"
            return "**No tables found in database**"
        
        output = [f"**Database Tables** ({len(results)} tables)\n"]
        
        for table in results:
            schema = table.get('TABLE_SCHEMA', 'dbo')
            name = table.get('TABLE_NAME', '')
            row_count = table.get('ROW_COUNT', 0) or 0
            table_type = table.get('TABLE_TYPE', 'TABLE')
            
            output.append(f"### {schema}.{name}")
            output.append(f"- Type: {table_type}")
            output.append(f"- Rows: {row_count:,}")
            output.append("")
        
        return "\n".join(output)
        
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(
    name="azure_sql_get_table_schema",
    annotations={
        "title": "Get Table Schema",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def get_table_schema(params: ColumnInfoInput) -> str:
    """
    Get detailed schema information for a specific table including columns, data types, and constraints.
    
    This tool retrieves complete schema information including column names, data types,
    nullable status, default values, and primary key information.
    
    Args:
        params (ColumnInfoInput): Input parameters containing:
            - table_name (str): Name of the table to get schema for
            - response_format (str): Output format ('markdown' or 'json')
    
    Returns:
        str: Table schema information in the specified format
        
    Schema (JSON format):
        {
            "table_name": "customers",
            "columns": [
                {
                    "column_name": "id",
                    "data_type": "int",
                    "is_nullable": "NO",
                    "column_default": null,
                    "is_primary_key": true
                }
            ]
        }
    """
    try:
        # Get column information
        query = """
            SELECT 
                c.COLUMN_NAME,
                c.DATA_TYPE,
                c.CHARACTER_MAXIMUM_LENGTH,
                c.NUMERIC_PRECISION,
                c.NUMERIC_SCALE,
                c.IS_NULLABLE,
                c.COLUMN_DEFAULT,
                CASE 
                    WHEN pk.COLUMN_NAME IS NOT NULL THEN 1 
                    ELSE 0 
                END as IS_PRIMARY_KEY
            FROM INFORMATION_SCHEMA.COLUMNS c
            LEFT JOIN (
                SELECT ku.TABLE_SCHEMA, ku.TABLE_NAME, ku.COLUMN_NAME
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc
                INNER JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS ku
                    ON tc.CONSTRAINT_TYPE = 'PRIMARY KEY' 
                    AND tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME
            ) pk 
            ON c.TABLE_SCHEMA = pk.TABLE_SCHEMA 
                AND c.TABLE_NAME = pk.TABLE_NAME 
                AND c.COLUMN_NAME = pk.COLUMN_NAME
            WHERE c.TABLE_NAME = ?
            ORDER BY c.ORDINAL_POSITION
        """
        
        results = execute_query(query, (params.table_name,))
        
        if not results:
            return f"**Error:** Table '{params.table_name}' not found"
        
        if params.response_format == ResponseFormat.JSON:
            return json.dumps({
                "table_name": params.table_name,
                "columns": results
            }, indent=2, default=str)
        
        # Markdown format
        output = [f"# Schema: {params.table_name}\n"]
        output.append(f"**Columns:** {len(results)}\n")
        
        # Create markdown table
        output.append("| Column | Type | Nullable | Default | Primary Key |")
        output.append("|--------|------|----------|---------|-------------|")
        
        for col in results:
            col_name = col['COLUMN_NAME']
            data_type = col['DATA_TYPE']
            
            # Add length/precision info
            if col['CHARACTER_MAXIMUM_LENGTH']:
                data_type += f"({col['CHARACTER_MAXIMUM_LENGTH']})"
            elif col['NUMERIC_PRECISION']:
                if col['NUMERIC_SCALE']:
                    data_type += f"({col['NUMERIC_PRECISION']},{col['NUMERIC_SCALE']})"
                else:
                    data_type += f"({col['NUMERIC_PRECISION']})"
            
            is_nullable = col['IS_NULLABLE']
            default = col['COLUMN_DEFAULT'] or "-"
            is_pk = "✓" if col['IS_PRIMARY_KEY'] else ""
            
            output.append(f"| {col_name} | {data_type} | {is_nullable} | {default} | {is_pk} |")
        
        return "\n".join(output)
        
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(
    name="azure_sql_get_table_data",
    annotations={
        "title": "Get Table Data",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def get_table_data(params: TableDataInput) -> str:
    """
    Retrieve data from a specific table with pagination support.
    
    This tool fetches rows from a table with support for limiting results and pagination.
    Use this for browsing table contents or getting sample data.
    
    Args:
        params (TableDataInput): Input parameters containing:
            - table_name (str): Name of the table to retrieve data from
            - limit (int): Maximum number of rows to return (1-1000, default: 100)
            - offset (int): Number of rows to skip for pagination (default: 0)
            - response_format (str): Output format ('markdown' or 'json')
    
    Returns:
        str: Table data in the specified format
        
    Schema (JSON format):
        {
            "table_name": "customers",
            "rows": [...],
            "count": 100,
            "offset": 0,
            "has_more": true
        }
    """
    try:
        # Get total count
        count_query = f"SELECT COUNT(*) as total FROM [{params.table_name}]"
        count_result = execute_query(count_query)
        total_rows = count_result[0]['total'] if count_result else 0
        
        # Get paginated data
        query = f"""
            SELECT * 
            FROM [{params.table_name}]
            ORDER BY (SELECT NULL)
            OFFSET ? ROWS
            FETCH NEXT ? ROWS ONLY
        """
        
        results = execute_query(query, (params.offset, params.limit))
        
        has_more = (params.offset + len(results)) < total_rows
        
        if params.response_format == ResponseFormat.JSON:
            return json.dumps({
                "table_name": params.table_name,
                "rows": results,
                "count": len(results),
                "total": total_rows,
                "offset": params.offset,
                "has_more": has_more,
                "next_offset": params.offset + len(results) if has_more else None
            }, indent=2, default=str)
        
        # Markdown format
        output = [f"# Data from {params.table_name}\n"]
        output.append(f"**Showing:** {len(results)} rows (offset: {params.offset}, total: {total_rows:,})")
        
        if has_more:
            output.append(f"**More data available** - use offset {params.offset + len(results)} to continue")
        
        output.append("")
        
        if not results:
            output.append("*No data found*")
            return "\n".join(output)
        
        # Create markdown table
        headers = list(results[0].keys())
        output.append("| " + " | ".join(headers) + " |")
        output.append("| " + " | ".join(["---"] * len(headers)) + " |")
        
        for row in results:
            values = [str(row.get(h, "")) for h in headers]
            output.append("| " + " | ".join(values) + " |")
        
        return "\n".join(output)
        
    except Exception as e:
        return _handle_db_error(e)


@mcp.tool(
    name="azure_sql_get_database_info",
    annotations={
        "title": "Get Database Information",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def get_database_info(response_format: ResponseFormat = ResponseFormat.MARKDOWN) -> str:
    """
    Get general information about the Azure SQL database including version, size, and statistics.
    
    This tool retrieves database-level information such as SQL Server version,
    database name, creation date, and other metadata.
    
    Args:
        response_format (ResponseFormat): Output format ('markdown' or 'json')
    
    Returns:
        str: Database information in the specified format
        
    Schema (JSON format):
        {
            "database_name": "mydb",
            "server_version": "Microsoft SQL Server 2019",
            "create_date": "2024-01-01",
            "tables_count": 15,
            "views_count": 5
        }
    """
    try:
        # Get database info
        info_query = """
            SELECT 
                DB_NAME() as database_name,
                @@VERSION as server_version,
                (SELECT create_date FROM sys.databases WHERE name = DB_NAME()) as create_date,
                (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE') as tables_count,
                (SELECT COUNT(*) FROM INFORMATION_SCHEMA.VIEWS) as views_count,
                (SELECT COUNT(*) FROM INFORMATION_SCHEMA.ROUTINES WHERE ROUTINE_TYPE = 'PROCEDURE') as procedures_count
        """
        
        result = execute_query(info_query)
        
        if not result:
            return "**Error:** Could not retrieve database information"
        
        info = result[0]
        
        if response_format == ResponseFormat.JSON:
            return json.dumps(info, indent=2, default=str)
        
        # Markdown format
        output = ["# Azure SQL Database Information\n"]
        output.append(f"**Database Name:** {info.get('database_name', 'N/A')}")
        output.append(f"**Created:** {info.get('create_date', 'N/A')}")
        output.append(f"\n## Server")
        
        version = info.get('server_version', '').split('\n')[0]
        output.append(f"**Version:** {version}")
        output.append(f"\n## Objects")
        output.append(f"- **Tables:** {info.get('tables_count', 0)}")
        output.append(f"- **Views:** {info.get('views_count', 0)}")
        output.append(f"- **Stored Procedures:** {info.get('procedures_count', 0)}")
        
        return "\n".join(output)
        
    except Exception as e:
        return _handle_db_error(e)


# ============================================================================
# Server Entry Point
# ============================================================================

if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    
    logger.info(f"Starting Azure SQL MCP server on 0.0.0.0:{port} (streamable HTTP)")
    logger.info(f"Database: {DB_SERVER}/{DB_NAME}")
    
    if not API_KEY:
        logger.warning(
            "WARNING: MCP_API_KEY is not set. The server is running WITHOUT authentication. "
            "Set MCP_API_KEY environment variable for production deployments."
        )
    
    # Use streamable HTTP transport for Copilot Studio and other HTTP MCP clients
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=port
    )
