"""Entry point for ``python -m mcp_server_azure_sql`` and ``uvx mcp-server-azure-sql``."""

import argparse

from .server import run_http, run_stdio


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Azure SQL MCP Server",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="Transport mode: 'stdio' for local testing (default), 'http' for deployment",
    )
    args = parser.parse_args()

    if args.transport == "http":
        run_http()
    else:
        run_stdio()


if __name__ == "__main__":
    main()
