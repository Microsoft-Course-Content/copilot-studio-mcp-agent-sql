# Azure SQL MCP Server - Quick Reference

## Installation (5 minutes)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure credentials
cp .env.example .env
# Edit .env with your Azure SQL details

# 3. Generate API key
python generate_api_key.py
# Copy the key into .env as MCP_API_KEY

# 4. Test connection
python test_server.py

# 5. Run server
python azure_sql_mcp.py          # HTTP (for Copilot Studio)
python azure_sql_mcp_local.py    # stdio (for local testing)
```

## Two Server Versions

| File | Transport | Use |
|------|-----------|-----|
| `azure_sql_mcp.py` | HTTP (`0.0.0.0:8000`) | Deploy to Azure / Docker / Copilot Studio |
| `azure_sql_mcp_local.py` | stdio | Local testing with MCP Inspector |

## Available Tools

| Tool Name | Purpose | Read-Only |
|-----------|---------|-----------|
| `azure_sql_execute_query` | Execute any SQL query | No |
| `azure_sql_list_tables` | List all database tables | Yes |
| `azure_sql_get_table_schema` | Get table column details | Yes |
| `azure_sql_get_table_data` | Retrieve table data with pagination | Yes |
| `azure_sql_get_database_info` | Get database metadata | Yes |

## Copilot Studio Setup

1. **Deploy** `azure_sql_mcp.py` to a public HTTPS endpoint
2. In Copilot Studio → Agent → **Tools** → **Add a tool** → **Model Context Protocol**
3. Fill in:
   - **Server Name:** `azure-sql-mcp`
   - **Description:** "Azure SQL Database integration"
   - **Server URL:** `https://your-deployment-url`
   - **Auth:** API Key → Header → `X-API-Key` → your generated key
4. Click **Create** — done

## Environment Variables

```bash
AZURE_SQL_SERVER=server.database.windows.net    # Required
AZURE_SQL_DATABASE=mydatabase                    # Required
AZURE_SQL_USERNAME=sqladmin                      # Required
AZURE_SQL_PASSWORD=password123                   # Required
AZURE_SQL_DRIVER=ODBC Driver 18 for SQL Server   # Optional (default shown)
MCP_API_KEY=your-generated-key                   # Required for production
PORT=8000                                        # Optional (default: 8000)
```

## Deployment Options

### Azure App Service
```bash
az webapp create --name azure-sql-mcp --resource-group mcp-servers --runtime "PYTHON:3.11"
az webapp config appsettings set --name azure-sql-mcp --settings AZURE_SQL_SERVER=... MCP_API_KEY=...
az webapp up --name azure-sql-mcp
```

### Docker
```bash
docker build -t azure-sql-mcp .
docker run -p 8000:8000 -e AZURE_SQL_SERVER=... -e MCP_API_KEY=... azure-sql-mcp
```

### Local + ngrok (testing only)
```bash
python azure_sql_mcp.py
ngrok http 8000
```

## Security Checklist

- [ ] Credentials in environment variables (not hardcoded)
- [ ] MCP_API_KEY set with a strong generated key
- [ ] HTTPS endpoint (required by Copilot Studio)
- [ ] Azure SQL firewall restricts access to server IP only
- [ ] Least-privilege database user
- [ ] No .env file in version control or shared archives
- [ ] Rotate credentials regularly

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Connection failed | Check `.env` credentials, verify Azure SQL firewall |
| ODBC driver not found | Install Microsoft ODBC Driver 18 |
| Tools not appearing | Check server logs, verify URL, refresh Copilot Studio |
| Auth failed | Ensure MCP_API_KEY matches in server and Copilot Studio |
| Connection refused | Verify server binds to `0.0.0.0`, check PORT |
| Query timeout | Optimize query, add indexes, increase timeout |

## Quick Test

```bash
# Test database connection
python test_server.py

# Test with MCP Inspector (stdio mode)
npx @modelcontextprotocol/inspector python azure_sql_mcp_local.py
```

## Support Files

| File | Purpose |
|------|---------|
| `README.md` | Complete documentation |
| `COPILOT_STUDIO_SETUP.md` | Deployment + Copilot Studio guide |
| `EXAMPLES.md` | Query examples |
| `Dockerfile` | Docker deployment |
| `test_server.py` | Connection testing |
| `generate_api_key.py` | Secure API key generator |
| `setup.sh` | Automated setup (Unix) |
