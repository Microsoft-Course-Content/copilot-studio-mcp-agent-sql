# Example Queries and Usage

This file contains example queries and usage patterns for the Azure SQL MCP Server.

## Tool Examples

### 1. Execute SQL Query

#### Simple SELECT Query
```json
{
  "query": "SELECT TOP 10 * FROM customers ORDER BY customer_id DESC",
  "response_format": "markdown"
}
```

#### Parameterized Query (Recommended for user input)
```json
{
  "query": "SELECT * FROM orders WHERE customer_id = ? AND status = ?",
  "params": [12345, "completed"],
  "response_format": "json"
}
```

#### Aggregate Query
```json
{
  "query": "SELECT category, COUNT(*) as product_count, AVG(price) as avg_price FROM products GROUP BY category",
  "response_format": "markdown"
}
```

#### Join Query
```json
{
  "query": "SELECT c.customer_name, COUNT(o.order_id) as order_count FROM customers c LEFT JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_name",
  "response_format": "json"
}
```

#### Insert Data
```json
{
  "query": "INSERT INTO customers (customer_name, email, city) VALUES (?, ?, ?)",
  "params": ["John Doe", "john@example.com", "Seattle"]
}
```

#### Update Data
```json
{
  "query": "UPDATE products SET price = price * 1.1 WHERE category = ?",
  "params": ["Electronics"]
}
```

#### Delete Data
```json
{
  "query": "DELETE FROM temp_data WHERE created_date < DATEADD(day, -30, GETDATE())"
}
```

---

### 2. List Tables

#### List All Tables
```json
{
  "response_format": "markdown"
}
```

#### Get Info About Specific Table
```json
{
  "table_name": "customers",
  "response_format": "json"
}
```

**Response (JSON):**
```json
{
  "tables": [
    {
      "TABLE_SCHEMA": "dbo",
      "TABLE_NAME": "customers",
      "TABLE_TYPE": "BASE TABLE",
      "ROW_COUNT": 15234
    }
  ]
}
```

---

### 3. Get Table Schema

#### Get Column Details
```json
{
  "table_name": "orders",
  "response_format": "markdown"
}
```

**Markdown Response:**
```markdown
# Schema: orders

**Columns:** 8

| Column | Type | Nullable | Default | Primary Key |
|--------|------|----------|---------|-------------|
| order_id | int | NO | - | ✓ |
| customer_id | int | NO | - | |
| order_date | datetime | NO | (getdate()) | |
| total_amount | decimal(10,2) | NO | - | |
| status | varchar(50) | NO | ('pending') | |
| shipping_address | varchar(255) | YES | - | |
| created_at | datetime | NO | (getdate()) | |
| updated_at | datetime | YES | - | |
```

---

### 4. Get Table Data

#### Get First 100 Rows
```json
{
  "table_name": "products",
  "limit": 100,
  "offset": 0,
  "response_format": "markdown"
}
```

#### Pagination - Next Page
```json
{
  "table_name": "products",
  "limit": 100,
  "offset": 100,
  "response_format": "json"
}
```

#### Small Sample
```json
{
  "table_name": "categories",
  "limit": 10,
  "response_format": "markdown"
}
```

**JSON Response:**
```json
{
  "table_name": "products",
  "rows": [
    {
      "product_id": 1,
      "product_name": "Laptop",
      "category": "Electronics",
      "price": 999.99
    }
  ],
  "count": 100,
  "total": 5432,
  "offset": 0,
  "has_more": true,
  "next_offset": 100
}
```

---

### 5. Get Database Info

```json
{
  "response_format": "markdown"
}
```

**Markdown Response:**
```markdown
# Azure SQL Database Information

**Database Name:** ProductionDB
**Created:** 2024-01-15 10:30:00

## Server
**Version:** Microsoft SQL Server 2019 (RTM-CU14)

## Objects
- **Tables:** 42
- **Views:** 8
- **Stored Procedures:** 15
```

---

## Common Use Cases

### Use Case 1: Data Exploration

**Step 1:** See what tables exist
```json
{
  "tool": "azure_sql_list_tables"
}
```

**Step 2:** Examine table structure
```json
{
  "tool": "azure_sql_get_table_schema",
  "params": {
    "table_name": "customers"
  }
}
```

**Step 3:** Sample the data
```json
{
  "tool": "azure_sql_get_table_data",
  "params": {
    "table_name": "customers",
    "limit": 20
  }
}
```

---

### Use Case 2: Data Analysis

**Find top customers by order value:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "SELECT TOP 10 c.customer_name, SUM(o.total_amount) as total_spent FROM customers c JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_name ORDER BY total_spent DESC"
  }
}
```

**Monthly sales trend:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "SELECT FORMAT(order_date, 'yyyy-MM') as month, COUNT(*) as order_count, SUM(total_amount) as revenue FROM orders WHERE order_date >= DATEADD(month, -6, GETDATE()) GROUP BY FORMAT(order_date, 'yyyy-MM') ORDER BY month"
  }
}
```

---

### Use Case 3: Data Quality Checks

**Find null values:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "SELECT COUNT(*) as missing_emails FROM customers WHERE email IS NULL OR email = ''"
  }
}
```

**Find duplicates:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "SELECT email, COUNT(*) as count FROM customers GROUP BY email HAVING COUNT(*) > 1"
  }
}
```

**Check date ranges:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "SELECT MIN(order_date) as earliest, MAX(order_date) as latest, COUNT(*) as total FROM orders"
  }
}
```

---

### Use Case 4: Data Modification

**Bulk update with validation:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "UPDATE products SET price = ? WHERE product_id = ? AND price < ?",
    "params": [49.99, 12345, 100]
  }
}
```

**Conditional insert:**
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "IF NOT EXISTS (SELECT 1 FROM customers WHERE email = ?) INSERT INTO customers (customer_name, email, city) VALUES (?, ?, ?)",
    "params": ["new@example.com", "New Customer", "new@example.com", "Portland"]
  }
}
```

---

## Natural Language Examples (for Copilot)

When using with Copilot Studio, users can ask in natural language:

### Data Retrieval
- "Show me all the tables in the database"
- "What columns does the orders table have?"
- "Get me the first 50 customers from the database"
- "Show me 10 sample products"

### Analysis
- "How many orders were placed last month?"
- "Which customer has the highest order total?"
- "What's the average product price by category?"
- "Show me sales trends for the last 6 months"

### Specific Queries
- "Find all customers in Seattle"
- "Show me pending orders from yesterday"
- "List products with price greater than $100"
- "Get customer details for email john@example.com"

### Data Quality
- "Are there any customers with missing email addresses?"
- "Find duplicate customer records"
- "Show me orders with invalid status values"

### Schema Questions
- "What's the primary key of the customers table?"
- "Which columns in the orders table allow null values?"
- "What's the data type of the price column in products?"

---

## SQL Best Practices

### Use Parameterized Queries
❌ **Don't:**
```json
{
  "query": "SELECT * FROM customers WHERE email = 'user@example.com'"
}
```

✅ **Do:**
```json
{
  "query": "SELECT * FROM customers WHERE email = ?",
  "params": ["user@example.com"]
}
```

### Limit Result Sets
❌ **Don't:**
```json
{
  "query": "SELECT * FROM large_table"
}
```

✅ **Do:**
```json
{
  "query": "SELECT TOP 100 * FROM large_table ORDER BY id DESC"
}
```

### Use Appropriate Indexes
```sql
-- Check for missing indexes
SELECT 
    t.name AS TableName,
    i.name AS IndexName,
    i.type_desc
FROM sys.tables t
LEFT JOIN sys.indexes i ON t.object_id = i.object_id
WHERE t.name = 'your_table_name'
```

### Format Dates Properly
```json
{
  "query": "SELECT FORMAT(order_date, 'yyyy-MM-dd') as order_date, COUNT(*) as count FROM orders GROUP BY FORMAT(order_date, 'yyyy-MM-dd')"
}
```

---

## Error Handling Examples

### Invalid Table Name
```json
{
  "tool": "azure_sql_get_table_data",
  "params": {
    "table_name": "nonexistent_table"
  }
}
```
**Response:** "Error: Invalid object name 'nonexistent_table'"

### SQL Syntax Error
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "SLECT * FROM customers"
  }
}
```
**Response:** "Error: SQL syntax error - Incorrect syntax near 'SLECT'"

### Permission Denied
```json
{
  "tool": "azure_sql_execute_query",
  "params": {
    "query": "DROP TABLE customers"
  }
}
```
**Response:** "Error: Data integrity violation - Cannot drop table 'customers' because it is being referenced by a foreign key constraint"

---

## Performance Tips

1. **Use SELECT with specific columns** instead of SELECT *
2. **Add WHERE clauses** to filter data at the database level
3. **Use indexes** for frequently queried columns
4. **Limit result sets** with TOP or OFFSET/FETCH
5. **Use EXISTS** instead of COUNT(*) when checking for existence
6. **Batch operations** when inserting/updating multiple rows

---

## Security Notes

1. **Never expose credentials** in queries or logs
2. **Always use parameterized queries** for user input
3. **Grant minimum necessary permissions** to database user
4. **Enable SQL audit logging** in Azure
5. **Use Azure SQL firewall rules** to restrict access
6. **Rotate passwords regularly**
7. **Monitor for suspicious query patterns**
