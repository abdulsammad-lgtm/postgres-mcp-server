from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    query: str = Field(..., description="SQL query string")
    params: list[Any] | dict[str, Any] | None = Field(None, description="Query parameters")
    limit: int | None = Field(None, ge=1, le=10_000, description="Maximum rows to return")
    offset: int | None = Field(None, ge=0, description="Number of rows to skip")


class QueryResponse(BaseModel):
    success: bool = True
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    execution_time_ms: float = 0.0
    message: str | None = None


class ColumnInfo(BaseModel):
    name: str
    data_type: str
    nullable: bool = True
    is_primary_key: bool = False
    is_unique: bool = False
    default: str | None = None
    comment: str | None = None


class IndexInfo(BaseModel):
    name: str
    definition: str
    unique: bool = False
    columns: list[str] = Field(default_factory=list)


class ConstraintInfo(BaseModel):
    name: str
    type: str
    definition: str
    columns: list[str] = Field(default_factory=list)


class TableInfo(BaseModel):
    schema_name: str
    table_name: str
    table_type: str = "TABLE"
    columns: list[ColumnInfo] = Field(default_factory=list)
    indexes: list[IndexInfo] = Field(default_factory=list)
    constraints: list[ConstraintInfo] = Field(default_factory=list)
    row_count: int | None = None
    description: str | None = None


class SchemaInfo(BaseModel):
    schema_name: str
    owner: str | None = None


class ViewInfo(BaseModel):
    schema_name: str
    view_name: str
    definition: str | None = None


class DatabaseInfo(BaseModel):
    version: str
    current_database: str
    current_user: str
    server_timezone: str
    encoding: str
    uptime: str | None = None
    connection_count: int | None = None
    max_connections: int | None = None


class HealthStatus(BaseModel):
    status: str
    database_connected: bool
    pool_size: int | None = None
    active_connections: int | None = None
    uptime_seconds: float | None = None


class ConnectionInfo(BaseModel):
    connected: bool
    pool_min: int | None = None
    pool_max: int | None = None
    pool_current_size: int | None = None
    pool_available: int | None = None


class ExplainResult(BaseModel):
    query: str
    plan: list[dict[str, Any]] = Field(default_factory=list)
    execution_time_ms: float = 0.0


class SQLCommandType(StrEnum):
    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    EXPLAIN = "EXPLAIN"


class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    details: str | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class Metrics(BaseModel):
    total_queries: int = 0
    total_selects: int = 0
    total_writes: int = 0
    total_errors: int = 0
    total_security_violations: int = 0
    average_execution_time_ms: float = 0.0
    uptime_seconds: float = 0.0
