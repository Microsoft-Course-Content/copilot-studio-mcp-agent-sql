"""Pydantic models for input validation."""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ResponseFormat(str, Enum):
    """Output format for tool responses."""

    MARKDOWN = "markdown"
    JSON = "json"


class QueryInput(BaseModel):
    """Input model for executing SQL queries."""

    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    query: str = Field(
        ...,
        description=("SQL query to execute (e.g., 'SELECT * FROM customers WHERE city = ?')"),
        min_length=1,
    )
    params: list[Any] | None = Field(
        default=None,
        description="Optional query parameters for parameterized queries (e.g., ['New York'])",
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable",
    )

    @field_validator("query")
    @classmethod
    def validate_query(cls, v: str) -> str:
        """Validate that the query is not empty and contains only one statement."""
        if not v.strip():
            raise ValueError("Query cannot be empty")
        # Prevent multiple statements (allow trailing semicolon)
        if ";" in v.strip()[:-1]:
            raise ValueError("Multiple statements not allowed for security reasons")
        return v.strip()


class TableInfoInput(BaseModel):
    """Input model for table information queries."""

    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    table_name: str | None = Field(
        default=None,
        description=(
            "Specific table name to get info about (e.g., 'customers'). "
            "Leave empty to list all tables."
        ),
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable",
    )


class TableDataInput(BaseModel):
    """Input model for retrieving table data."""

    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    table_name: str = Field(
        ...,
        description="Name of the table to retrieve data from (e.g., 'customers')",
        min_length=1,
    )
    limit: int = Field(
        default=100,
        description="Maximum number of rows to return",
        ge=1,
        le=1000,
    )
    offset: int = Field(
        default=0,
        description="Number of rows to skip for pagination",
        ge=0,
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable",
    )


class ColumnInfoInput(BaseModel):
    """Input model for getting column information."""

    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    table_name: str = Field(
        ...,
        description="Name of the table to get columns for (e.g., 'customers')",
        min_length=1,
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable",
    )
