# Copilot Studio Integration Guide

This guide explains how to deploy the Azure SQL MCP server and connect it to Microsoft Copilot Studio.

## Architecture Overview

```
Copilot Studio Agent  ──HTTPS──>  Your MCP Server  ──ODBC──>  Azure SQL Database
     (MCP Client)              (azure_sql_mcp.py)           (your-server.database.windows.net)
```

Your custom MCP server acts as a bridge between Copilot Studio (the MCP client) and your Azure SQL database. Unlike the built-in Dataverse MCP server, this is an **external** MCP server — it does NOT need to be registered in the Power Platform Admin Center.

## Deployment Options

### Option 1: Azure App Service (Recommended for Production)

#### Step 1: Prepare for Deployment

The `azure_sql_mcp.py` file is already configured for HTTP deployment. Verify the entry point uses streamable HTTP:

```python
# This is already set in azure_sql_mcp.py — no changes needed
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=port
    )
```

#### Step 2: Deploy to Azure App Service

```bash
# Install Azure CLI and login
az login

# Create resource group (if needed)
az group create --name mcp-servers --location eastus

# Create App Service plan
az appservice plan create --name mcp-plan --resource-group mcp-servers --sku B1 --is-linux

# Create web app
az webapp create --name azure-sql-mcp --resource-group mcp-servers --plan mcp-plan --runtime "PYTHON:3.11"

# Generate an API key first
python generate_api_key.py

# Configure environment variables (replace with your actual values)
az webapp config appsettings set --name azure-sql-mcp --resource-group mcp-servers --settings \
    AZURE_SQL_SERVER="your-server.database.windows.net" \
    AZURE_SQL_DATABASE="your-database" \
    AZURE_SQL_USERNAME="your-username" \
    AZURE_SQL_PASSWORD="your-password" \
    AZURE_SQL_DRIVER="ODBC Driver 18 for SQL Server" \
    MCP_API_KEY="paste-your-generated-api-key-here"

# Set the startup command
az webapp config set --name azure-sql-mcp --resource-group mcp-servers --startup-file "python azure_sql_mcp.py"

# Deploy code
az webapp up --name azure-sql-mcp --resource-group mcp-servers
```

Your server will be available at: `https://azure-sql-mcp.azurewebsites.net`

#### Step 3: Verify Deployment

Open your browser and navigate to:
```
https://azure-sql-mcp.azurewebsites.net/mcp
```

You should see the MCP endpoint responding (the exact response depends on the MCP SDK version).

### Option 2: Docker Container

#### Step 1: Build and Run

A `Dockerfile` is included in the project:

```bash
# Build the image
docker build -t azure-sql-mcp .

# Run the container
docker run -p 8000:8000 \
    -e AZURE_SQL_SERVER="your-server.database.windows.net" \
    -e AZURE_SQL_DATABASE="your-database" \
    -e AZURE_SQL_USERNAME="your-username" \
    -e AZURE_SQL_PASSWORD="your-password" \
    -e AZURE_SQL_DRIVER="ODBC Driver 18 for SQL Server" \
    -e MCP_API_KEY="your-api-key" \
    azure-sql-mcp
```

#### Step 2: Deploy to Azure Container Registry + App Service

```bash
# Create container registry
az acr create --name mcpservers --resource-group mcp-servers --sku Basic

# Build and push
az acr build --registry mcpservers --image azure-sql-mcp:latest .

# Deploy to App Service from the registry
az webapp create --name azure-sql-mcp \
    --resource-group mcp-servers \
    --plan mcp-plan \
    --deployment-container-image-name mcpservers.azurecr.io/azure-sql-mcp:latest
```

### Option 3: Local Testing with ngrok

For quick testing without full deployment:

1. Run the HTTP server locally:
```bash
python azure_sql_mcp.py
```

2. In another terminal, expose with ngrok:
```bash
ngrok http 8000
```

3. Use the ngrok HTTPS URL (e.g., `https://abc123.ngrok-free.app`) in Copilot Studio.

**Note:** ngrok URLs change on restart and have usage limits. Use for testing only.

---

## Copilot Studio Configuration

### Step 1: Open Copilot Studio

1. Go to **https://copilotstudio.microsoft.com**
2. Navigate to your agent (or create a new one)
3. Ensure you are in the correct environment

### Step 2: Add the MCP Server as a Tool

1. In the agent editor, go to the **Tools** section in the left navigation
2. Click **+ Add a tool**
3. In the tool selection dialog, search for **"Model Context Protocol"** or look under connectors
4. Select **Model Context Protocol** and click **Add**

### Step 3: Configure Server Details

Fill in the MCP server configuration form:

| Field | Value |
|-------|-------|
| **Server name** | `azure-sql-mcp` (or any descriptive name) |
| **Server description** | `Provides access to Azure SQL Database for querying tables, retrieving data, and inspecting schema. Supports SQL query execution, table listing, schema inspection, and data retrieval with pagination.` |
| **Server URL** | Your deployed HTTPS URL (e.g., `https://azure-sql-mcp.azurewebsites.net`) |

### Step 4: Configure Authentication

| Field | Value |
|-------|-------|
| **Authentication type** | API key |
| **Type** | Header |
| **Header name** | `X-API-Key` |
| **Value** | The API key you generated with `generate_api_key.py` and set in `MCP_API_KEY` |

> **Important:** The API key you enter here MUST match the `MCP_API_KEY` value set in your server's environment variables.

### Step 5: Create and Verify

1. Click **Create** in Copilot Studio
2. Wait for the server to be validated (Copilot Studio will test the connection)
3. You should see your tools listed:
   - `azure_sql_execute_query`
   - `azure_sql_list_tables`
   - `azure_sql_get_table_schema`
   - `azure_sql_get_table_data`
   - `azure_sql_get_database_info`

### Step 6: Test with Natural Language

Open the **Test your agent** pane and try:

- "Show me all tables in the database"
- "What's the schema of the customers table?"
- "Get the first 10 rows from the orders table"
- "How many customers are from Seattle?"
- "Run this query: SELECT COUNT(*) FROM products WHERE category = 'Electronics'"

The agent will automatically use the appropriate MCP tools to answer.

---

## Environment Variables Summary

Set these in your deployment environment:

| Variable | Required | Description | Example |
|----------|----------|-------------|---------|
| `AZURE_SQL_SERVER` | Yes | SQL Server hostname | `myserver.database.windows.net` |
| `AZURE_SQL_DATABASE` | Yes | Database name | `mydatabase` |
| `AZURE_SQL_USERNAME` | Yes | Database username | `sqladmin` |
| `AZURE_SQL_PASSWORD` | Yes | Database password | `YourSecurePassword!` |
| `AZURE_SQL_DRIVER` | No | ODBC driver name | `ODBC Driver 18 for SQL Server` |
| `MCP_API_KEY` | Yes* | API key for authentication | (generated by `generate_api_key.py`) |
| `PORT` | No | Server port (default: 8000) | `8000` |

\* Required for production. The server will warn if not set.

---

## Troubleshooting Copilot Studio Integration

### "Server URL is not valid"

- Ensure your server is accessible from the internet (not just localhost)
- Verify the URL includes `https://` (Copilot Studio requires HTTPS)
- For local testing, use ngrok to get an HTTPS URL
- Check that your server is actually running and responding

### "Authentication failed"

- Verify the API key in Copilot Studio matches the `MCP_API_KEY` in your server environment
- Check the header name is exactly `X-API-Key`
- Check server logs for authentication errors

### Tools not appearing

- Check server logs for startup errors
- Verify all tools are properly decorated with `@mcp.tool()`
- Ensure the server started successfully (check for database connection errors)
- Try removing and re-adding the tool in Copilot Studio

### Queries failing / timeout

- Check Azure SQL firewall allows connections from your deployment's IP address
- Verify database credentials are correct in environment variables
- Check server logs for detailed error messages
- Test queries directly against the database first
- For Azure App Service, check the Outbound IP addresses and add them to SQL firewall

### "Connection refused" or "Cannot connect"

- Ensure `azure_sql_mcp.py` is binding to `0.0.0.0` (not `127.0.0.1`)
- Verify the `PORT` environment variable matches your hosting platform's expected port
- For Azure App Service, the platform sets `PORT` automatically — do not override it

---

## Security Checklist

- [ ] Use environment variables for ALL credentials (never hardcode)
- [ ] Set `MCP_API_KEY` with a strong, generated key
- [ ] Use HTTPS for the server URL (required by Copilot Studio)
- [ ] Configure Azure SQL firewall to allow ONLY your server's IP
- [ ] Use a least-privilege database user (not `sa` or server admin)
- [ ] Enable Azure SQL auditing for compliance
- [ ] Regularly rotate passwords and API keys
- [ ] Never include `.env` files in shared archives or version control
- [ ] Monitor server logs for suspicious activity

---

## Additional Resources

- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Azure App Service Documentation](https://docs.microsoft.com/azure/app-service/)
- [Azure SQL Database Documentation](https://docs.microsoft.com/azure/sql-database/)
- [Copilot Studio Documentation](https://learn.microsoft.com/microsoft-copilot-studio/)
