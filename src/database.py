from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any, cast

import asyncpg

from src.config import settings
from src.logger import log
from src.models import (
    ColumnInfo,
    ConstraintInfo,
    DatabaseInfo,
    HealthStatus,
    IndexInfo,
    Metrics,
    SchemaInfo,
    TableInfo,
    ViewInfo,
)


class MetricsCollector:
    def __init__(self) -> None:
        self.total_queries: int = 0
        self.total_selects: int = 0
        self.total_writes: int = 0
        self.total_errors: int = 0
        self.total_security_violations: int = 0
        self.total_execution_time: float = 0.0
        self._start_time: float = time.time()

    def record_query(self, command_type: str, execution_time: float) -> None:
        self.total_queries += 1
        self.total_execution_time += execution_time
        if command_type == "SELECT":
            self.total_selects += 1
        else:
            self.total_writes += 1

    def record_error(self) -> None:
        self.total_errors += 1

    def record_security_violation(self) -> None:
        self.total_security_violations += 1

    def get_metrics(self) -> Metrics:
        avg_time = 0.0
        if self.total_queries > 0:
            avg_time = self.total_execution_time / self.total_queries
        return Metrics(
            total_queries=self.total_queries,
            total_selects=self.total_selects,
            total_writes=self.total_writes,
            total_errors=self.total_errors,
            total_security_violations=self.total_security_violations,
            average_execution_time_ms=round(avg_time * 1000, 2),
            uptime_seconds=round(time.time() - self._start_time, 2),
        )


class SchemaCache:
    def __init__(self, ttl: int = 300) -> None:
        self._cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._ttl = ttl

    def get(self, key: str) -> Any | None:
        if key not in self._cache:
            return None
        value, expires_at = self._cache[key]
        if time.time() > expires_at:
            del self._cache[key]
            return None
        self._cache.move_to_end(key)
        return value

    def set(self, key: str, value: Any) -> None:
        self._cache[key] = (value, time.time() + self._ttl)
        self._cache.move_to_end(key)
        if len(self._cache) > 1000:
            self._cache.popitem(last=False)

    def invalidate(self, key: str | None = None) -> None:
        if key is None:
            self._cache.clear()
        elif key in self._cache:
            del self._cache[key]


class DatabaseManager:
    def __init__(self) -> None:
        self._pool: asyncpg.Pool | None = None
        self._closed: bool = False
        self._lock: asyncio.Lock = asyncio.Lock()
        self._start_time: float = 0.0
        self.metrics = MetricsCollector()
        self._cache = SchemaCache(ttl=settings.cache_ttl)

    async def connect(self) -> None:
        async with self._lock:
            if self._pool is not None:
                return
            log.info(
                "Connecting to PostgreSQL",
                host=settings.postgres_host,
                port=settings.postgres_port,
                database=settings.postgres_database,
                user=settings.postgres_user,
            )
            self._pool = await asyncpg.create_pool(
                dsn=settings.dsn,
                min_size=settings.postgres_min_connections,
                max_size=settings.postgres_max_connections,
                command_timeout=settings.query_timeout,
                timeout=settings.query_timeout,
            )
            self._start_time = time.time()
            log.info("Connected to PostgreSQL", pool_size=settings.postgres_max_connections)

    async def close(self) -> None:
        async with self._lock:
            if self._pool is None or self._closed:
                return
            self._closed = True
            pool = self._pool
            self._pool = None
            await pool.close()
            log.info("Disconnected from PostgreSQL")

    @property
    def pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._pool

    async def execute_with_retry(
        self,
        query: str,
        params: list[Any] | dict[str, Any] | None = None,
        command_type: str = "SELECT",
        timeout: int | None = None,
    ) -> list[asyncpg.Record]:
        last_error: Exception | None = None
        effective_timeout = timeout or settings.query_timeout

        for attempt in range(1, settings.retry_max_attempts + 1):
            try:
                async with self.pool.acquire() as conn:
                    prepared = await conn.prepare(query, timeout=effective_timeout)
                    if params is not None:
                        if isinstance(params, dict):
                            result = await prepared.fetch(**params)
                        else:
                            result = await prepared.fetch(*params)
                    else:
                        result = await prepared.fetch()
                    return cast("list[asyncpg.Record]", result)
            except (asyncpg.InterfaceError, asyncpg.ConnectionDoesNotExistError, OSError) as exc:
                last_error = exc
                log.warning(
                    "Database connection error, reconnecting",
                    attempt=attempt,
                    error=str(exc),
                )
                await self.reconnect()
                if attempt < settings.retry_max_attempts:
                    delay = min(
                        settings.retry_base_delay * (2 ** (attempt - 1)),
                        settings.retry_max_delay,
                    )
                    await asyncio.sleep(delay)
            except asyncpg.QueryCanceledError as exc:
                raise TimeoutError(f"Query timed out after {effective_timeout}s") from exc
            except Exception as exc:
                last_error = exc
                raise

        raise last_error or RuntimeError("Query failed after retries")

    async def reconnect(self) -> None:
        await self.close()
        self._closed = False
        await self.connect()

    async def execute(self, query: str, params: list[Any] | dict[str, Any] | None = None) -> str | None:
        async with self.pool.acquire() as conn:
            prepared = await conn.prepare(query, timeout=settings.query_timeout)
            if params is not None:
                if isinstance(params, dict):
                    result = await prepared.fetch(**params)
                else:
                    result = await prepared.fetch(*params)
            else:
                result = await prepared.fetch()
            if result:
                return str(result[0][0]) if result[0] else None
            return None

    async def execute_returning(
        self, query: str, params: list[Any] | dict[str, Any] | None = None
    ) -> list[asyncpg.Record]:
        async with self.pool.acquire() as conn:
            prepared = await conn.prepare(query, timeout=settings.query_timeout)
            if params is not None:
                if isinstance(params, dict):
                    result = await prepared.fetch(**params)
                else:
                    result = await prepared.fetch(*params)
            else:
                result = await prepared.fetch()
            return cast("list[asyncpg.Record]", result)

    async def list_tables(self, schema: str | None = None) -> list[TableInfo]:
        cache_key = f"tables:{schema or 'all'}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        where_clause = ""
        params: list[str] = []
        if schema:
            where_clause = "AND n.nspname = $1"
            params.append(schema)

        query = f"""
            SELECT
                n.nspname AS schema_name,
                c.relname AS table_name,
                c.reltuples::bigint AS row_count,
                pg_catalog.obj_description(c.oid, 'pg_class') AS description
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r', 'p')
            AND n.nspname NOT IN ('pg_catalog', 'information_schema')
            {where_clause}
            ORDER BY n.nspname, c.relname
        """

        rows = await self.execute_with_retry(query, params)
        tables = []
        for row in rows:
            table_info = TableInfo(
                schema_name=row["schema_name"],
                table_name=row["table_name"],
                row_count=row.get("row_count"),
                description=row.get("description"),
            )
            tables.append(table_info)

        self._cache.set(cache_key, tables)
        return tables

    async def describe_table(self, schema: str, table: str) -> TableInfo:
        cache_key = f"describe:{schema}.{table}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        columns = await self._get_columns(schema, table)
        indexes = await self._get_indexes(schema, table)
        constraints = await self._get_constraints(schema, table)

        info = TableInfo(
            schema_name=schema,
            table_name=table,
            columns=columns,
            indexes=indexes,
            constraints=constraints,
        )
        self._cache.set(cache_key, info)
        return info

    async def _get_columns(self, schema: str, table: str) -> list[ColumnInfo]:
        pk_columns = await self._get_primary_key_columns(schema, table)
        unique_columns = await self._get_unique_columns(schema, table)

        query = """
            SELECT
                a.attname AS column_name,
                pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
                NOT a.attnotnull AS nullable,
                d.adbin AS default_raw,
                pg_catalog.col_description(a.attrelid, a.attnum) AS comment
            FROM pg_catalog.pg_attribute a
            LEFT JOIN pg_catalog.pg_attrdef d ON a.attrelid = d.adrelid AND a.attnum = d.adnum
            WHERE a.attrelid = (
                SELECT c.oid
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = $1 AND c.relname = $2
            )
            AND a.attnum > 0
            AND NOT a.attisdropped
            ORDER BY a.attnum
        """

        rows = await self.execute_with_retry(query, [schema, table])
        columns_list = []
        for row in rows:
            col_name = row["column_name"]
            default = row.get("default_raw")
            if default and default.startswith("("):
                default = default.strip("()'")

            columns_list.append(
                ColumnInfo(
                    name=col_name,
                    data_type=row["data_type"],
                    nullable=row["nullable"],
                    is_primary_key=col_name in pk_columns,
                    is_unique=col_name in unique_columns,
                    default=default,
                    comment=row.get("comment"),
                )
            )
        return columns_list

    async def _get_primary_key_columns(self, schema: str, table: str) -> set[str]:
        query = """
            SELECT a.attname
            FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
            WHERE i.indrelid = (
                SELECT c.oid
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = $1 AND c.relname = $2
            )
            AND i.indisprimary
        """
        rows = await self.execute_with_retry(query, [schema, table])
        return {row["attname"] for row in rows}

    async def _get_unique_columns(self, schema: str, table: str) -> set[str]:
        query = """
            SELECT a.attname
            FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
            WHERE i.indrelid = (
                SELECT c.oid
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = $1 AND c.relname = $2
            )
            AND i.indisunique
            AND NOT i.indisprimary
        """
        rows = await self.execute_with_retry(query, [schema, table])
        return {row["attname"] for row in rows}

    async def _get_indexes(self, schema: str, table: str) -> list[IndexInfo]:
        query = """
            SELECT
                i.relname AS index_name,
                pg_catalog.pg_get_indexdef(idx.indexrelid) AS definition,
                idx.indisunique AS is_unique,
                ARRAY(
                    SELECT a.attname
                    FROM pg_catalog.pg_attribute a
                    WHERE a.attrelid = idx.indrelid
                    AND a.attnum = ANY(idx.indkey)
                    AND a.attnum > 0
                ) AS columns
            FROM pg_catalog.pg_index idx
            JOIN pg_catalog.pg_class i ON i.oid = idx.indexrelid
            WHERE idx.indrelid = (
                SELECT c.oid
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = $1 AND c.relname = $2
            )
            ORDER BY i.relname
        """
        rows = await self.execute_with_retry(query, [schema, table])
        return [
            IndexInfo(
                name=row["index_name"],
                definition=row["definition"],
                unique=row["is_unique"],
                columns=list(row["columns"]) if row["columns"] else [],
            )
            for row in rows
        ]

    async def _get_constraints(self, schema: str, table: str) -> list[ConstraintInfo]:
        query = """
            SELECT
                con.conname AS constraint_name,
                con.contype AS constraint_type,
                pg_catalog.pg_get_constraintdef(con.oid, true) AS definition,
                ARRAY(
                    SELECT a.attname
                    FROM pg_catalog.pg_attribute a
                    WHERE a.attrelid = con.conrelid
                    AND a.attnum = ANY(con.conkey)
                    AND a.attnum > 0
                ) AS columns
            FROM pg_catalog.pg_constraint con
            WHERE con.conrelid = (
                SELECT c.oid
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = $1 AND c.relname = $2
            )
            ORDER BY con.contype, con.conname
        """
        rows = await self.execute_with_retry(query, [schema, table])
        type_map = {"p": "PRIMARY KEY", "u": "UNIQUE", "f": "FOREIGN KEY", "c": "CHECK", "t": "TRIGGER", "x": "EXCLUDE"}
        return [
            ConstraintInfo(
                name=row["constraint_name"],
                type=type_map.get(row["constraint_type"], row["constraint_type"]),
                definition=row["definition"],
                columns=list(row["columns"]) if row["columns"] else [],
            )
            for row in rows
        ]

    async def list_schemas(self) -> list[SchemaInfo]:
        cache_key = "schemas"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        query = """
            SELECT
                n.nspname AS schema_name,
                pg_catalog.pg_get_userbyid(n.nspowner) AS owner
            FROM pg_catalog.pg_namespace n
            WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
            AND n.nspname !~ '^pg_'
            ORDER BY n.nspname
        """
        rows = await self.execute_with_retry(query)
        schemas = [
            SchemaInfo(schema_name=row["schema_name"], owner=row.get("owner"))
            for row in rows
        ]
        self._cache.set(cache_key, schemas)
        return schemas

    async def list_views(self, schema: str | None = None) -> list[ViewInfo]:
        cache_key = f"views:{schema or 'all'}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        where_clause = ""
        params: list[str] = []
        if schema:
            where_clause = "AND n.nspname = $1"
            params.append(schema)

        query = f"""
            SELECT
                n.nspname AS schema_name,
                c.relname AS view_name,
                pg_catalog.pg_get_viewdef(c.oid, true) AS definition
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind = 'v'
            AND n.nspname NOT IN ('pg_catalog', 'information_schema')
            {where_clause}
            ORDER BY n.nspname, c.relname
        """
        rows = await self.execute_with_retry(query, params if params else None)
        views = [
            ViewInfo(
                schema_name=row["schema_name"],
                view_name=row["view_name"],
                definition=row.get("definition"),
            )
            for row in rows
        ]
        self._cache.set(cache_key, views)
        return views

    async def get_database_info(self) -> DatabaseInfo:
        query = """
            SELECT
                version() AS version,
                current_database() AS current_database,
                current_user AS current_user,
                current_setting('timezone') AS server_timezone,
                current_setting('server_encoding') AS encoding,
                pg_postmaster_start_time AS uptime,
                (SELECT count(*) FROM pg_stat_activity) AS connection_count,
                current_setting('max_connections')::int AS max_connections
        """
        row = (await self.execute_with_retry(query))[0]
        return DatabaseInfo(
            version=row["version"],
            current_database=row["current_database"],
            current_user=row["current_user"],
            server_timezone=row["server_timezone"],
            encoding=row["encoding"],
            uptime=str(row.get("uptime", "")) if row.get("uptime") else None,
            connection_count=row.get("connection_count"),
            max_connections=row.get("max_connections"),
        )

    async def health_check(self) -> HealthStatus:
        try:
            row = await self.execute_with_retry("SELECT 1 AS ok")
            connected = len(row) > 0
            pool_size = None
            active = None
            if self._pool is not None:
                pool_size = self._pool.get_size() if hasattr(self._pool, "get_size") else None
            return HealthStatus(
                status="healthy" if connected else "unhealthy",
                database_connected=connected,
                pool_size=pool_size,
                active_connections=active,
                uptime_seconds=round(time.time() - self._start_time, 2) if self._start_time else 0.0,
            )
        except Exception:
            return HealthStatus(
                status="unhealthy",
                database_connected=False,
                uptime_seconds=round(time.time() - self._start_time, 2) if self._start_time else 0.0,
            )

    async def get_connection_status(self) -> dict[str, Any]:
        if self._pool is None:
            return {"connected": False}
        try:
            async with self._pool.acquire() as conn:
                result = await conn.fetchval("SELECT 1")
                return {
                    "connected": result == 1,
                    "pool_min": settings.postgres_min_connections,
                    "pool_max": settings.postgres_max_connections,
                    "pool_current_size": self._pool.get_size() if hasattr(self._pool, "get_size") else None,
                    "pool_available": self._pool.get_size() if hasattr(self._pool, "get_size") else None,
                }
        except Exception:
            return {"connected": False}

    async def execute_explain(self, query: str) -> list[dict[str, Any]]:
        explain_query = f"EXPLAIN (FORMAT JSON, ANALYZE false, BUFFERS false) {query}"
        result = await self.execute_with_retry(explain_query, command_type="EXPLAIN")
        if result and result[0]:
            plan = result[0][0]
            if isinstance(plan, list):
                return plan
            return [{"Query Plan": plan}]
        return []

    def invalidate_cache(self, key: str | None = None) -> None:
        self._cache.invalidate(key)

    async def begin_transaction(self) -> asyncpg.Connection:
        conn = await self.pool.acquire()
        await conn.execute("BEGIN")
        return conn

    async def commit_transaction(self, conn: asyncpg.Connection) -> None:
        try:
            await conn.execute("COMMIT")
        finally:
            await self.pool.release(conn)

    async def rollback_transaction(self, conn: asyncpg.Connection) -> None:
        try:
            await conn.execute("ROLLBACK")
        finally:
            await self.pool.release(conn)

    def is_connected(self) -> bool:
        return self._pool is not None and not self._closed


db = DatabaseManager()
