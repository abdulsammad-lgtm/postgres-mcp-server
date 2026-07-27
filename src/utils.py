from __future__ import annotations

from typing import Any

from src.models import ErrorResponse


def format_timedelta(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    parts = []
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def create_error_response(error: str, details: str | None = None) -> ErrorResponse:
    return ErrorResponse(error=error, details=details)


def sanitize_query_for_logging(query: str, max_len: int = 500) -> str:
    if len(query) > max_len:
        return query[:max_len] + "..."
    return query


def convert_records_to_lists(
    records: list[Any],
) -> tuple[list[str], list[list[Any]]]:
    if not records:
        return [], []
    columns = list(records[0].keys())
    rows = [[col for col in record.values()] for record in records]
    return columns, rows
