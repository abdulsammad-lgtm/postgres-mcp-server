from __future__ import annotations

import signal
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.config import settings
from src.database import db
from src.logger import log, setup_logging
from src.models import QueryRequest
from src.tools import (
    connection_status_tool,
    database_info_tool,
    describe_table_tool,
    execute_query_tool,
    execute_select_tool,
    explain_query_tool,
    health_check_tool,
    list_schemas_tool,
    list_tables_tool,
    list_views_tool,
    metrics_tool,
)


@asynccontextmanager
async def lifespan(server: FastMCP) -> AsyncGenerator[None, None]:
    setup_logging()
    log.info("Starting PostgreSQL MCP Server", read_only=settings.is_read_only)
    await db.connect()
    try:
        yield
    finally:
        log.info("Shutting down PostgreSQL MCP Server")
        await db.close()


mcp = FastMCP(
    name="postgres-mcp-server",
    lifespan=lifespan,
)


@mcp.tool(name="list_tables", description="List all tables in the database, optionally filtered by schema")
async def list_tables(schema: str | None = None) -> dict[str, Any]:
    return await list_tables_tool(schema)


@mcp.tool(
    name="describe_table",
    description="Get detailed info about a table including columns, types, constraints, and indexes",
)
async def describe_table(schema: str, table: str) -> dict[str, Any]:
    return await describe_table_tool(schema, table)


@mcp.tool(name="execute_select", description="Execute a SELECT query with optional parameters, pagination, and limit")
async def execute_select(
    query: str,
    params: list[Any] | dict[str, Any] | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    request = QueryRequest(query=query, params=params, limit=limit, offset=offset)
    return await execute_select_tool(request)


@mcp.tool(name="execute_query", description="Execute INSERT, UPDATE, or DELETE queries (only when write is enabled)")
async def execute_query(
    query: str,
    params: list[Any] | dict[str, Any] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    request = QueryRequest(query=query, params=params, limit=limit, offset=None)
    return await execute_query_tool(request)


@mcp.tool(name="list_schemas", description="List all schemas in the database")
async def list_schemas() -> dict[str, Any]:
    return await list_schemas_tool()


@mcp.tool(name="list_views", description="List all views in the database, optionally filtered by schema")
async def list_views(schema: str | None = None) -> dict[str, Any]:
    return await list_views_tool(schema)


@mcp.tool(name="explain_query", description="Get the PostgreSQL execution plan for a SELECT query")
async def explain_query(query: str) -> dict[str, Any]:
    return await explain_query_tool(query)


@mcp.tool(name="database_info", description="Get database version, current database, user, timezone, and encoding")
async def database_info() -> dict[str, Any]:
    return await database_info_tool()


@mcp.tool(name="health_check", description="Check the health status of the database connection")
async def health_check() -> dict[str, Any]:
    return await health_check_tool()


@mcp.tool(name="connection_status", description="Get current database connection pool status")
async def connection_status() -> dict[str, Any]:
    return await connection_status_tool()


@mcp.tool(name="metrics", description="Get server metrics including query counts and execution times")
async def metrics() -> dict[str, Any]:
    return await metrics_tool()


@mcp.prompt()
def system_prompt() -> str:
    mode = "read-only" if settings.is_read_only else "read-write"
    return f"""You are connected to a PostgreSQL database via MCP.

Mode: {mode}
Max rows per query: {settings.max_rows}
Query timeout: {settings.query_timeout}s

Available tools:
- list_tables: List all tables, optionally filter by schema
- describe_table: Get table schema, columns, types, constraints, indexes
- execute_select: Run SELECT queries with parameters and pagination
- execute_query: Run INSERT/UPDATE/DELETE (only in read-write mode)
- list_schemas: List all database schemas
- list_views: List all views
- explain_query: Get query execution plan
- database_info: Get database version, encoding, timezone
- health_check: Check database connection health
- connection_status: Get connection pool status
- metrics: Get server metrics

Always use execute_select for SELECT queries and execute_query for write operations.
Use list_schemas and list_tables to discover the database structure before querying.
"""


def handle_signal(signum: int, frame: object) -> None:
    log.info("Received signal", signal=signum)
    sys.exit(0)


def main() -> None:
    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    log.info(
        "PostgreSQL MCP Server configured",
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_database,
        read_only=settings.is_read_only,
        max_rows=settings.max_rows,
        query_timeout=settings.query_timeout,
        rate_limit=settings.rate_limit,
    )

    mcp.run()


if __name__ == "__main__":
    main()
