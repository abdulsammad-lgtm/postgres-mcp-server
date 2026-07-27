from __future__ import annotations

import re
from typing import Any

from sqlparse import parse as sql_parse
from sqlparse.sql import Statement, Token
from sqlparse.tokens import DDL, DML, Keyword, Name

from src.models import SQLCommandType

BLOCKED_COMMANDS: set[str] = {
    "DROP",
    "ALTER",
    "TRUNCATE",
    "CREATE DATABASE",
    "DROP DATABASE",
    "COPY",
    "VACUUM",
    "GRANT",
    "REVOKE",
    "CREATE EXTENSION",
}

ALLOWED_COMMANDS: set[str] = {
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "EXPLAIN",
}

SQL_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"--", re.IGNORECASE),
    re.compile(r"/\*.*?\*/", re.IGNORECASE),
    re.compile(r";\s*(?:DROP|ALTER|TRUNCATE|CREATE|COPY|VACUUM|GRANT|REVOKE)", re.IGNORECASE),
    re.compile(r"\bEXEC\b", re.IGNORECASE),
    re.compile(r"\bEXECUTE\b", re.IGNORECASE),
    re.compile(r"\bUNION\b.*\bSELECT\b", re.IGNORECASE),
    re.compile(r"\bINTO\s+OUTFILE\b", re.IGNORECASE),
    re.compile(r"\bINTO\s+DUMPFILE\b", re.IGNORECASE),
    re.compile(r"\bLOAD\s+FILE\b", re.IGNORECASE),
    re.compile(r"\bINFORMATION_SCHEMA\b", re.IGNORECASE),
    re.compile(r"\bPG_SLEEP\b", re.IGNORECASE),
    re.compile(r"\bPG_READ_FILE\b", re.IGNORECASE),
    re.compile(r"\bLOOP\b", re.IGNORECASE),
    re.compile(r"\bWHILE\b", re.IGNORECASE),
    re.compile(r"\bDECLARE\b", re.IGNORECASE),
    re.compile(r"\bFETCH\b", re.IGNORECASE),
    re.compile(r"\bCURSOR\b", re.IGNORECASE),
]


class SecurityError(Exception):
    def __init__(self, message: str, details: str | None = None) -> None:
        self.message = message
        self.details = details
        super().__init__(message)


def _is_token_type(token: Token, token_type: Any) -> bool:
    return token.ttype is not None and token.ttype in token_type


def _get_command_from_token(token: Token) -> str | None:
    if _is_token_type(token, DML) or _is_token_type(token, DDL):
        return str(token.value) if token.value else None
    if _is_token_type(token, Keyword):
        upper = str(token.value).upper() if token.value else ""
        if upper in ALLOWED_COMMANDS or upper in BLOCKED_COMMANDS:
            return str(token.value)
    if token.ttype is Name and str(token.value).upper() in ("SELECT",):
        return str(token.value)
    return None


def _get_command_type(statement: Statement) -> str | None:
    for token in statement.tokens:
        if token.is_whitespace or token.is_group:
            continue
        result = _get_command_from_token(token)
        if result:
            return result

    for token in statement.tokens:
        if token.is_group:
            for sub in token.tokens:
                result = _get_command_from_token(sub)
                if result:
                    return result
    return None


def validate_sql(query: str) -> SQLCommandType:
    if not query or not query.strip():
        raise SecurityError("Empty query", "Query string is empty or whitespace only")

    for pattern in SQL_INJECTION_PATTERNS:
        if pattern.search(query):
            raise SecurityError(
                "Potential SQL injection detected",
                f"Query matched suspicious pattern: {pattern.pattern}",
            )

    try:
        statements = sql_parse(query)
    except Exception as exc:
        raise SecurityError("Failed to parse SQL", str(exc)) from exc

    if not statements:
        raise SecurityError("No SQL statements found", "Query parsed to empty list")

    if len(statements) > 1:
        raise SecurityError(
            "Multiple SQL statements are not allowed",
            f"Found {len(statements)} statements in a single query",
        )

    statement = statements[0]
    command = _get_command_type(statement)

    if command is None:
        raise SecurityError("Could not determine SQL command type", query[:100])

    command_upper = command.upper()
    query_upper = query.strip().upper()

    for blocked in BLOCKED_COMMANDS:
        if query_upper.startswith(blocked.upper()) or command_upper == blocked.upper():
            raise SecurityError(
                f"Command '{command_upper}' is not allowed",
                f"Blocked command: {blocked}",
            )

    if command_upper == "SELECT" or command_upper.startswith("SELECT"):
        return SQLCommandType.SELECT

    if command_upper == "INSERT" or command_upper.startswith("INSERT"):
        return SQLCommandType.INSERT

    if command_upper == "UPDATE" or command_upper.startswith("UPDATE"):
        return SQLCommandType.UPDATE

    if command_upper == "DELETE" or command_upper.startswith("DELETE"):
        return SQLCommandType.DELETE

    if command_upper == "EXPLAIN" or command_upper.startswith("EXPLAIN"):
        return SQLCommandType.EXPLAIN

    raise SecurityError(f"Unsupported command: {command_upper}", query[:100])


def validate_select_only(sql: str) -> None:
    for pattern in SQL_INJECTION_PATTERNS:
        if pattern.search(sql):
            raise SecurityError(
                "Potential SQL injection in SELECT query",
                f"Matched pattern: {pattern.pattern}",
            )

    try:
        statements = sql_parse(sql)
    except Exception as exc:
        raise SecurityError("Failed to parse SELECT SQL", str(exc)) from exc

    if not statements:
        raise SecurityError("No SQL statements found")

    if len(statements) > 1:
        raise SecurityError(
            "Multiple SQL statements are not allowed",
            f"Found {len(statements)} statements",
        )

    statement = statements[0]
    command = _get_command_type(statement)

    if command is None or command.upper() != "SELECT":
        raise SecurityError(
            "Only SELECT queries are allowed",
            f"Got: {command}",
        )
