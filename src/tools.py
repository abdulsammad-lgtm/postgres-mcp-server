from __future__ import annotations

import time
from typing import Any

from src.config import settings
from src.database import db
from src.logger import log
from src.models import ExplainResult, QueryRequest, QueryResponse
from src.security import SecurityError, validate_select_only, validate_sql
from src.utils import convert_records_to_lists, create_error_response, sanitize_query_for_logging


class RateLimiter:
    def __init__(self, max_requests: int = 60, window: int = 60) -> None:
        self.max_requests = max_requests
        self.window = window
        self._request_times: list[float] = []

    def check(self) -> bool:
        now = time.monotonic()
        cutoff = now - self.window
        self._request_times = [t for t in self._request_times if t > cutoff]
        if len(self._request_times) >= self.max_requests:
            return False
        self._request_times.append(now)
        return True


rate_limiter = RateLimiter(max_requests=settings.rate_limit, window=settings.rate_window)


def _check_rate_limit() -> None:
    if not rate_limiter.check():
        raise SecurityError(
            "Rate limit exceeded",
            f"Max {settings.rate_limit} requests per {settings.rate_window}s",
        )


async def list_tables_tool(schema: str | None = None) -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        tables = await db.list_tables(schema)
        elapsed = time.monotonic() - start
        db.metrics.record_query("SELECT", elapsed)
        log.info("Listed tables", schema=schema, count=len(tables), time_ms=round(elapsed * 1000, 2))
        return {
            "success": True,
            "tables": [t.model_dump() for t in tables],
            "count": len(tables),
            "execution_time_ms": round(elapsed * 1000, 2),
        }
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Failed to list tables", error=str(exc), time_ms=round(elapsed * 1000, 2))
        return create_error_response(str(exc)).model_dump()


async def describe_table_tool(schema: str, table: str) -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        info = await db.describe_table(schema, table)
        elapsed = time.monotonic() - start
        db.metrics.record_query("SELECT", elapsed)
        log.info("Described table", schema=schema, table=table, time_ms=round(elapsed * 1000, 2))
        return {
            "success": True,
            "table": info.model_dump(),
            "execution_time_ms": round(elapsed * 1000, 2),
        }
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Failed to describe table", schema=schema, table=table, error=str(exc))
        return create_error_response(str(exc)).model_dump()


async def execute_select_tool(request: QueryRequest) -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        validate_select_only(request.query)

        effective_limit = min(request.limit or settings.max_rows, settings.max_rows)
        effective_offset = request.offset or 0

        sql = request.query.strip().rstrip(";").strip()
        sql = f"SELECT * FROM ({sql}) AS _sub LIMIT {effective_limit} OFFSET {effective_offset}"

        log.info(
            "Executing SELECT",
            query=sanitize_query_for_logging(sql),
            limit=effective_limit,
            offset=effective_offset,
        )

        result = await db.execute_with_retry(sql, request.params, command_type="SELECT")

        columns, rows = convert_records_to_lists(result)
        elapsed = time.monotonic() - start
        db.metrics.record_query("SELECT", elapsed)

        return QueryResponse(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            execution_time_ms=round(elapsed * 1000, 2),
        ).model_dump()
    except SecurityError as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_security_violation()
        log.warning("Security violation in SELECT", error=str(exc))
        return create_error_response(exc.message, exc.details).model_dump()
    except TimeoutError as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("SELECT timed out", error=str(exc))
        return create_error_response(str(exc), "Query exceeded timeout").model_dump()
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("SELECT failed", error=str(exc), query=sanitize_query_for_logging(request.query))
        return create_error_response(str(exc)).model_dump()


async def execute_query_tool(request: QueryRequest) -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        command_type = validate_sql(request.query)

        if command_type.value in ("SELECT",):
            return create_error_response(
                "Use execute_select for SELECT queries", "SELECT queries must use the execute_select tool"
            ).model_dump()

        if settings.is_read_only and command_type.value not in ("SELECT", "EXPLAIN"):
            return create_error_response(
                "Write operations are disabled",
                "Server is configured as read-only. Set ALLOW_WRITE=true or READ_ONLY=false to enable.",
            ).model_dump()

        effective_limit = min(request.limit or settings.max_rows, settings.max_rows)

        sql = request.query.strip().rstrip(";").strip()

        log.info(
            "Executing query",
            command=command_type.value,
            query=sanitize_query_for_logging(sql),
        )

        result = await db.execute_with_retry(sql, request.params, command_type=command_type.value)
        columns, rows = convert_records_to_lists(result)

        if len(rows) > effective_limit:
            rows = rows[:effective_limit]

        elapsed = time.monotonic() - start
        db.metrics.record_query(command_type.value, elapsed)

        return QueryResponse(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            execution_time_ms=round(elapsed * 1000, 2),
            message=f"{command_type.value} executed successfully",
        ).model_dump()
    except SecurityError as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_security_violation()
        log.warning("Security violation in query", error=str(exc))
        return create_error_response(exc.message, exc.details).model_dump()
    except TimeoutError as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Query timed out", error=str(exc))
        return create_error_response(str(exc), "Query exceeded timeout").model_dump()
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Query failed", error=str(exc), query=sanitize_query_for_logging(request.query))
        return create_error_response(str(exc)).model_dump()


async def list_schemas_tool() -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        schemas = await db.list_schemas()
        elapsed = time.monotonic() - start
        db.metrics.record_query("SELECT", elapsed)
        log.info("Listed schemas", count=len(schemas), time_ms=round(elapsed * 1000, 2))
        return {
            "success": True,
            "schemas": [s.model_dump() for s in schemas],
            "count": len(schemas),
            "execution_time_ms": round(elapsed * 1000, 2),
        }
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Failed to list schemas", error=str(exc))
        return create_error_response(str(exc)).model_dump()


async def list_views_tool(schema: str | None = None) -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        views = await db.list_views(schema)
        elapsed = time.monotonic() - start
        db.metrics.record_query("SELECT", elapsed)
        log.info("Listed views", schema=schema, count=len(views), time_ms=round(elapsed * 1000, 2))
        return {
            "success": True,
            "views": [v.model_dump() for v in views],
            "count": len(views),
            "execution_time_ms": round(elapsed * 1000, 2),
        }
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Failed to list views", error=str(exc))
        return create_error_response(str(exc)).model_dump()


async def explain_query_tool(query: str) -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        validate_select_only(query)
        plan = await db.execute_explain(query)
        elapsed = time.monotonic() - start
        db.metrics.record_query("EXPLAIN", elapsed)
        log.info("Explained query", time_ms=round(elapsed * 1000, 2))
        return ExplainResult(
            query=query,
            plan=plan,
            execution_time_ms=round(elapsed * 1000, 2),
        ).model_dump()
    except SecurityError as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_security_violation()
        log.warning("Security violation in EXPLAIN", error=str(exc))
        return create_error_response(exc.message, exc.details).model_dump()
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("EXPLAIN failed", error=str(exc))
        return create_error_response(str(exc)).model_dump()


async def database_info_tool() -> dict[str, Any]:
    _check_rate_limit()
    start = time.monotonic()
    try:
        info = await db.get_database_info()
        elapsed = time.monotonic() - start
        db.metrics.record_query("SELECT", elapsed)
        log.info("Retrieved database info", time_ms=round(elapsed * 1000, 2))
        return {"success": True, "database_info": info.model_dump(), "execution_time_ms": round(elapsed * 1000, 2)}
    except Exception as exc:
        elapsed = time.monotonic() - start
        db.metrics.record_error()
        log.error("Failed to get database info", error=str(exc))
        return create_error_response(str(exc)).model_dump()


async def health_check_tool() -> dict[str, Any]:
    start = time.monotonic()
    health = await db.health_check()
    elapsed = time.monotonic() - start
    return {"success": True, "health": health.model_dump(), "execution_time_ms": round(elapsed * 1000, 2)}


async def connection_status_tool() -> dict[str, Any]:
    start = time.monotonic()
    status = await db.get_connection_status()
    elapsed = time.monotonic() - start
    return {"success": True, "connection": status, "execution_time_ms": round(elapsed * 1000, 2)}


async def metrics_tool() -> dict[str, Any]:
    metrics = db.metrics.get_metrics()
    return {"success": True, "metrics": metrics.model_dump()}
