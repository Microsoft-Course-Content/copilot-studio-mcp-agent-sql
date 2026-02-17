"""Tests for Pydantic input models."""

import pytest

from mcp_server_azure_sql.models import (
    ColumnInfoInput,
    QueryInput,
    ResponseFormat,
    TableDataInput,
    TableInfoInput,
)


class TestQueryInput:
    def test_valid_select(self):
        q = QueryInput(query="SELECT * FROM customers")
        assert q.query == "SELECT * FROM customers"
        assert q.params is None
        assert q.response_format == ResponseFormat.MARKDOWN

    def test_valid_with_params(self):
        q = QueryInput(
            query="SELECT * FROM customers WHERE city = ?",
            params=["Seattle"],
            response_format=ResponseFormat.JSON,
        )
        assert q.params == ["Seattle"]
        assert q.response_format == ResponseFormat.JSON

    def test_trailing_semicolon_allowed(self):
        q = QueryInput(query="SELECT 1;")
        assert q.query == "SELECT 1;"

    def test_empty_query_rejected(self):
        with pytest.raises(ValueError):
            QueryInput(query="   ")

    def test_multiple_statements_rejected(self):
        with pytest.raises(ValueError):
            QueryInput(query="SELECT 1; DROP TABLE users")

    def test_extra_fields_rejected(self):
        with pytest.raises(ValueError):
            QueryInput(query="SELECT 1", unknown_field="bad")

    def test_whitespace_stripped(self):
        q = QueryInput(query="  SELECT 1  ")
        assert q.query == "SELECT 1"


class TestTableInfoInput:
    def test_defaults(self):
        t = TableInfoInput()
        assert t.table_name is None
        assert t.response_format == ResponseFormat.MARKDOWN

    def test_with_table_name(self):
        t = TableInfoInput(table_name="orders", response_format=ResponseFormat.JSON)
        assert t.table_name == "orders"


class TestTableDataInput:
    def test_defaults(self):
        t = TableDataInput(table_name="customers")
        assert t.limit == 100
        assert t.offset == 0

    def test_custom_pagination(self):
        t = TableDataInput(table_name="orders", limit=50, offset=200)
        assert t.limit == 50
        assert t.offset == 200

    def test_limit_bounds(self):
        with pytest.raises(ValueError):
            TableDataInput(table_name="t", limit=0)
        with pytest.raises(ValueError):
            TableDataInput(table_name="t", limit=1001)

    def test_offset_non_negative(self):
        with pytest.raises(ValueError):
            TableDataInput(table_name="t", offset=-1)

    def test_empty_table_name_rejected(self):
        with pytest.raises(ValueError):
            TableDataInput(table_name="")


class TestColumnInfoInput:
    def test_valid(self):
        c = ColumnInfoInput(table_name="products")
        assert c.table_name == "products"
        assert c.response_format == ResponseFormat.MARKDOWN

    def test_empty_table_name_rejected(self):
        with pytest.raises(ValueError):
            ColumnInfoInput(table_name="")
