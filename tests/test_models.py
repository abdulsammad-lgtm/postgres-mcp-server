from __future__ import annotations

from datetime import datetime

from src.models import (
    ColumnInfo,
    ConstraintInfo,
    DatabaseInfo,
    ErrorResponse,
    HealthStatus,
    IndexInfo,
    Metrics,
    QueryRequest,
    QueryResponse,
    SchemaInfo,
    TableInfo,
    ViewInfo,
)


class TestModels:
    def test_query_request_defaults(self) -> None:
        req = QueryRequest(query="SELECT 1")
        assert req.query == "SELECT 1"
        assert req.params is None
        assert req.limit is None
        assert req.offset is None

    def test_query_request_with_params(self) -> None:
        req = QueryRequest(query="SELECT * FROM users WHERE id = $1", params=[1])
        assert req.params == [1]

    def test_query_request_limit_validation(self) -> None:
        req = QueryRequest(query="SELECT 1", limit=100)
        assert req.limit == 100

    def test_query_response_defaults(self) -> None:
        resp = QueryResponse()
        assert resp.success is True
        assert resp.columns == []
        assert resp.rows == []
        assert resp.row_count == 0
        assert resp.execution_time_ms == 0.0

    def test_query_response_with_data(self) -> None:
        resp = QueryResponse(columns=["id", "name"], rows=[[1, "Alice"]], row_count=1)
        assert resp.columns == ["id", "name"]
        assert resp.rows == [[1, "Alice"]]
        assert resp.row_count == 1

    def test_column_info(self) -> None:
        col = ColumnInfo(name="id", data_type="integer", is_primary_key=True)
        assert col.name == "id"
        assert col.data_type == "integer"
        assert col.is_primary_key is True
        assert col.nullable is True

    def test_index_info(self) -> None:
        idx = IndexInfo(name="idx_users_id", definition="CREATE INDEX", columns=["id"])
        assert idx.name == "idx_users_id"
        assert idx.columns == ["id"]

    def test_constraint_info(self) -> None:
        con = ConstraintInfo(name="pk_users", type="PRIMARY KEY", definition="PRIMARY KEY (id)")
        assert con.type == "PRIMARY KEY"

    def test_table_info(self) -> None:
        col = ColumnInfo(name="id", data_type="integer")
        table = TableInfo(schema_name="public", table_name="users", columns=[col])
        assert table.schema_name == "public"
        assert table.table_name == "users"
        assert len(table.columns) == 1

    def test_schema_info(self) -> None:
        schema = SchemaInfo(schema_name="public", owner="postgres")
        assert schema.schema_name == "public"
        assert schema.owner == "postgres"

    def test_view_info(self) -> None:
        view = ViewInfo(schema_name="public", view_name="active_users")
        assert view.view_name == "active_users"

    def test_database_info(self) -> None:
        info = DatabaseInfo(
            version="16.0",
            current_database="postgres",
            current_user="postgres",
            server_timezone="UTC",
            encoding="UTF8",
        )
        assert info.version == "16.0"

    def test_health_status_healthy(self) -> None:
        health = HealthStatus(status="healthy", database_connected=True)
        assert health.status == "healthy"
        assert health.database_connected is True

    def test_health_status_unhealthy(self) -> None:
        health = HealthStatus(status="unhealthy", database_connected=False)
        assert health.status == "unhealthy"

    def test_error_response(self) -> None:
        error = ErrorResponse(error="Something went wrong", details="Detail here")
        assert error.success is False
        assert error.error == "Something went wrong"
        assert error.details == "Detail here"
        assert error.timestamp is not None

    def test_error_response_timestamp_format(self) -> None:
        error = ErrorResponse(error="test")
        datetime.fromisoformat(error.timestamp)

    def test_metrics_defaults(self) -> None:
        metrics = Metrics()
        assert metrics.total_queries == 0
        assert metrics.total_errors == 0
        assert metrics.average_execution_time_ms == 0.0

    def test_metrics_with_values(self) -> None:
        metrics = Metrics(
            total_queries=100,
            total_selects=80,
            total_writes=20,
            total_errors=2,
            average_execution_time_ms=15.5,
            uptime_seconds=3600,
        )
        assert metrics.total_queries == 100
        assert metrics.total_selects == 80
