# Azure SQL MCP Server

A Model Context Protocol (MCP) server for interacting with Azure SQL databases. This server provides tools for querying, schema inspection, and data retrieval from Azure SQL databases — designed to integrate with **Microsoft Copilot Studio** and other MCP clients.

## Features

- **Execute SQL Queries**: Run SELECT, INSERT, UPDATE, DELETE statements
- **List Tables**: Get all tables in the database with row counts
- **Get Table Schema**: Retrieve detailed column information, data types, and constraints
- **Retrieve Table Data**: Fetch data with pagination support
- **Database Info**: Get database metadata and statistics
- **HTTP Transport**: Streamable HTTP for Copilot Studio integration
- **Thread-safe**: Connection pooling for concurrent HTTP requests
- **Two versions**: `azure_sql_mcp.py` (HTTP deployment) and `azure_sql_mcp_local.py` (stdio local testing)

## Prerequisites

### 1. Python 3.8 or higher

### 2. ODBC Driver for SQL Server

**Windows:**
- Download and install [Microsoft ODBC Driver 18 for SQL Server](https://docs.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server)

**macOS:**
```bash
brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
brew update
brew install msodbcsql18 mssql-tools18
```

**Linux (Ubuntu/Debian):**
```bash
curl https://packages.microsoft.com/keys/microsoft.asc | sudo apt-key add -
curl https://packages.microsoft.com/config/ubuntu/$(lsb_release -rs)/prod.list | sudo tee /etc/apt/sources.list.d/mssql-release.list
sudo apt-get update
sudo ACCEPT_EULA=Y apt-get install -y msodbcsql18
```

### 3. Azure SQL Database

You need:
- An Azure SQL Database instance
- Server hostname (e.g., `myserver.database.windows.net`)
- Database name
- Username and password with appropriate permissions

## Installation

### 1. Clone or download this repository

```bash
git clone <your-repo-url>
cd MCP_server_setup_CopilotStudio
```

### 2. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy the example environment file and fill in your Azure SQL details:

```bash
cp .env.example .env
```

Edit `.env` and add your Azure SQL credentials:

```env
AZURE_SQL_SERVER=your-server.database.windows.net
AZURE_SQL_DATABASE=your-database-name
AZURE_SQL_USERNAME=your-username
AZURE_SQL_PASSWORD=your-password
AZURE_SQL_DRIVER=ODBC Driver 18 for SQL Server
MCP_API_KEY=your-api-key-here
```

Generate a secure API key:

```bash
python generate_api_key.py
```

**Security Note:** Never commit the `.env` file to version control. It's already in `.gitignore`.

### 4. Test your connection

```bash
python test_server.py
```

## Usage

### Two Server Versions

| File | Transport | Use Case |
|------|-----------|----------|
| `azure_sql_mcp.py` | **Streamable HTTP** | Deployment to Azure App Service, Docker, or any hosting. Connect from Copilot Studio. |
| `azure_sql_mcp_local.py` | **stdio** | Local testing with MCP Inspector or local MCP clients. |

### Running Locally (stdio — for testing)

```bash
# Direct run
python azure_sql_mcp_local.py

# With MCP Inspector
npx @modelcontextprotocol/inspector python azure_sql_mcp_local.py
```

### Running for Deployment (HTTP — for Copilot Studio)

```bash
python azure_sql_mcp.py
```

This starts the server on `http://0.0.0.0:8000` with streamable HTTP transport.

### Configuring for Copilot Studio

See **[COPILOT_STUDIO_SETUP.md](COPILOT_STUDIO_SETUP.md)** for the complete step-by-step guide.

Quick summary:
1. Deploy this server to a public HTTPS endpoint
2. In Copilot Studio → your agent → **Tools** → **Add a tool** → **Model Context Protocol**
3. Enter server name, description, URL, and API key
4. Done — the agent can now use natural language to query your database

## Available Tools

### 1. `azure_sql_execute_query`

Execute any SQL query on the database.

**Parameters:**
- `query` (string, required): SQL query to execute
- `params` (array, optional): Query parameters for parameterized queries
- `response_format` (string): Output format — "markdown" or "json" (default: markdown)

**Examples:**

```json
{
  "query": "SELECT * FROM customers WHERE city = ?",
  "params": ["Seattle"],
  "response_format": "markdown"
}
```

### 2. `azure_sql_list_tables`

List all tables in the database or get info about a specific table.

**Parameters:**
- `table_name` (string, optional): Specific table to get info about
- `response_format` (string): Output format

### 3. `azure_sql_get_table_schema`

Get detailed schema information for a table.

**Parameters:**
- `table_name` (string, required): Name of the table
- `response_format` (string): Output format

### 4. `azure_sql_get_table_data`

Retrieve data from a table with pagination.

**Parameters:**
- `table_name` (string, required): Name of the table
- `limit` (integer): Max rows to return (1-1000, default: 100)
- `offset` (integer): Rows to skip for pagination (default: 0)
- `response_format` (string): Output format

### 5. `azure_sql_get_database_info`

Get general database information and statistics.

**Parameters:**
- `response_format` (string): Output format

## Security Best Practices

1. **Use Environment Variables**: Never hardcode credentials in the code
2. **Parameterized Queries**: Always use query parameters to prevent SQL injection
3. **Least Privilege**: Grant database user only necessary permissions
4. **Network Security**: Use Azure SQL firewall rules to restrict access
5. **Connection Encryption**: Always use encrypted connections (enabled by default)
6. **API Authentication**: Always set `MCP_API_KEY` for production deployments
7. **HTTPS Only**: Copilot Studio requires HTTPS — never expose HTTP endpoints publicly

## Troubleshooting

### Connection Issues

**Error: "Could not connect to database"**

1. Check your credentials in `.env`
2. Verify Azure SQL firewall allows your IP address
3. Ensure ODBC driver is installed correctly
4. Test connection string manually

**Check installed ODBC drivers:**

```bash
# Windows (PowerShell)
Get-OdbcDriver

# macOS/Linux
odbcinst -q -d
```

### ODBC Driver Not Found

If you get "ODBC Driver 18 for SQL Server not found":

1. Install the driver (see Prerequisites)
2. Try using Driver 17: Set `AZURE_SQL_DRIVER=ODBC Driver 17 for SQL Server` in `.env`

### Query Execution Errors

- Check SQL syntax in your query
- Verify table and column names exist
- Ensure user has necessary permissions
- Use parameterized queries for variables

## Project Structure

```
MCP_server_setup_CopilotStudio/
├── azure_sql_mcp.py           # Main server — HTTP transport (for deployment)
├── azure_sql_mcp_local.py     # Local server — stdio transport (for testing)
├── requirements.txt           # Python dependencies
├── .env.example               # Environment variables template
├── .env                       # Your actual config (not in git)
├── .gitignore                 # Git ignore file
├── Dockerfile                 # Docker deployment
├── Procfile                   # Azure App Service / Heroku
├── runtime.txt                # Python version specification
├── startup.txt                # Azure App Service startup command
├── generate_api_key.py        # Generate secure API keys
├── setup.sh                   # Automated setup script (Unix)
├── test_server.py             # Connection and tool testing
├── test_server_chatbot.py     # Chat interface for testing
├── COPILOT_STUDIO_SETUP.md    # Copilot Studio integration guide
├── EXAMPLES.md                # Query examples
├── QUICK_REFERENCE.md         # Quick reference card
├── README.md                  # This file
└── LICENSE                    # MIT License
```

## License

MIT License — See [LICENSE](LICENSE) file for details.

## Support

For issues and questions:
- Check the [Troubleshooting](#troubleshooting) section
- Review Azure SQL documentation
- Check MCP SDK documentation: https://github.com/modelcontextprotocol/python-sdk
- Copilot Studio documentation: https://learn.microsoft.com/microsoft-copilot-studio/
