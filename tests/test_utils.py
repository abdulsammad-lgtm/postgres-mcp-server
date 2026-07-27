from __future__ import annotations

from src.utils import convert_records_to_lists, create_error_response, format_timedelta, sanitize_query_for_logging


class TestFormatTimedelta:
    def test_seconds(self) -> None:
        assert format_timedelta(30) == "30s"

    def test_minutes(self) -> None:
        assert format_timedelta(125) == "2m 5s"

    def test_hours(self) -> None:
        assert format_timedelta(3661) == "1h 1m 1s"

    def test_zero(self) -> None:
        assert format_timedelta(0) == "0s"

    def test_large(self) -> None:
        assert format_timedelta(100000) == "27h 46m 40s"


class TestCreateErrorResponse:
    def test_basic_error(self) -> None:
        error = create_error_response("Test error")
        assert error.success is False
        assert error.error == "Test error"
        assert error.details is None
        assert error.timestamp is not None

    def test_error_with_details(self) -> None:
        error = create_error_response("Test error", "Detailed info")
        assert error.details == "Detailed info"

    def test_timestamp_format(self) -> None:
        from datetime import datetime
        error = create_error_response("test")
        datetime.fromisoformat(error.timestamp)


class TestSanitizeQueryForLogging:
    def test_short_query(self) -> None:
        result = sanitize_query_for_logging("SELECT 1")
        assert result == "SELECT 1"

    def test_long_query_truncated(self) -> None:
        query = "SELECT * FROM " + "a" * 600
        result = sanitize_query_for_logging(query, max_len=500)
        assert len(result) == 503
        assert result.endswith("...")

    def test_exact_max_len(self) -> None:
        query = "a" * 500
        result = sanitize_query_for_logging(query, max_len=500)
        assert result == query

    def test_default_max_len(self) -> None:
        query = "SELECT * FROM users WHERE id = 1"
        result = sanitize_query_for_logging(query)
        assert result == query


class TestConvertRecordsToLists:
    def test_empty_records(self) -> None:
        columns, rows = convert_records_to_lists([])
        assert columns == []
        assert rows == []

    def test_single_record(self) -> None:
        class MockRecord:
            def keys(self):
                return ["id", "name"]

            def values(self):
                return [1, "Alice"]

        columns, rows = convert_records_to_lists([MockRecord()])
        assert columns == ["id", "name"]
        assert rows == [[1, "Alice"]]

    def test_multiple_records(self) -> None:
        class MockRecord:
            def __init__(self, data: dict):
                self._data = data

            def keys(self):
                return list(self._data.keys())

            def values(self):
                return list(self._data.values())

        records = [
            MockRecord({"id": 1, "name": "Alice"}),
            MockRecord({"id": 2, "name": "Bob"}),
        ]
        columns, rows = convert_records_to_lists(records)
        assert columns == ["id", "name"]
        assert rows == [[1, "Alice"], [2, "Bob"]]
