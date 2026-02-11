#!/usr/bin/env python3
"""
Generate a secure API key for the Azure SQL MCP Server.

Usage:
    python generate_api_key.py
"""

import secrets


def generate_api_key(length: int = 32) -> str:
    """Generate a cryptographically secure API key."""
    return secrets.token_hex(length)


if __name__ == "__main__":
    api_key = generate_api_key()
    
    print("\n" + "=" * 60)
    print("  Generated API Key")
    print("=" * 60)
    print(f"\n{api_key}\n")
    print("=" * 60)
    print("\nNext Steps:\n")
    print("1. Add to your .env file:")
    print(f'   MCP_API_KEY={api_key}')
    print("\n2. Set in Azure App Service:")
    print(f'   az webapp config appsettings set --name azure-sql-mcp \\')
    print(f'     --resource-group mcp-servers --settings MCP_API_KEY="{api_key}"')
    print("\n3. Enter the SAME key in Copilot Studio authentication section")
    print("\n   WARNING: Keep this key secret! Anyone with this key can")
    print("   access your database through the MCP server.")
    print("")
