from __future__ import annotations

import pytest

from src.models import SQLCommandType
from src.security import SecurityError, validate_sql


class TestSecurityValidation:
    def test_select_query(self) -> None:
        result = validate_sql("SELECT * FROM users")
        assert result == SQLCommandType.SELECT

    def test_insert_query(self) -> None:
        result = validate_sql("INSERT INTO users (name) VALUES ('test')")
        assert result == SQLCommandType.INSERT

    def test_update_query(self) -> None:
        result = validate_sql("UPDATE users SET name = 'test' WHERE id = 1")
        assert result == SQLCommandType.UPDATE

    def test_delete_query(self) -> None:
        result = validate_sql("DELETE FROM users WHERE id = 1")
        assert result == SQLCommandType.DELETE

    def test_explain_query(self) -> None:
        result = validate_sql("EXPLAIN SELECT * FROM users")
        assert result == SQLCommandType.EXPLAIN

    def test_drop_table_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("DROP TABLE users")

    def test_alter_table_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("ALTER TABLE users ADD COLUMN x INT")

    def test_truncate_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("TRUNCATE TABLE users")

    def test_create_database_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("CREATE DATABASE test")

    def test_drop_database_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("DROP DATABASE test")

    def test_copy_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("COPY users TO '/tmp/file.csv'")

    def test_vacuum_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("VACUUM")

    def test_grant_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("GRANT ALL ON users TO test")

    def test_revoke_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("REVOKE ALL ON users FROM test")

    def test_create_extension_rejected(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("CREATE EXTENSION pgcrypto")

    def test_multiple_statements_rejected(self) -> None:
        with pytest.raises(SecurityError, match="Multiple"):
            validate_sql("SELECT * FROM users; SELECT * FROM orders")

    def test_empty_query_rejected(self) -> None:
        with pytest.raises(SecurityError, match="Empty"):
            validate_sql("")

    def test_whitespace_query_rejected(self) -> None:
        with pytest.raises(SecurityError, match="Empty"):
            validate_sql("   ")

    def test_comment_injection_detected(self) -> None:
        with pytest.raises(SecurityError, match="injection"):
            validate_sql("SELECT * FROM users /* comment */")

    def test_union_injection_detected(self) -> None:
        with pytest.raises(SecurityError, match="injection"):
            validate_sql("SELECT * FROM users UNION SELECT * FROM admins")

    def test_pg_sleep_detected(self) -> None:
        with pytest.raises(SecurityError, match="injection"):
            validate_sql("SELECT * FROM users WHERE id = pg_sleep(10)")

    def test_case_insensitive_blocked_commands(self) -> None:
        with pytest.raises(SecurityError, match="not allowed"):
            validate_sql("drop table users")

    def test_select_with_complex_syntax(self) -> None:
        query = (
            "SELECT a.id, b.name FROM users a JOIN orders b ON a.id = b.user_id "
            "WHERE b.total > 100 ORDER BY b.total DESC"
        )
        result = validate_sql(query)
        assert result == SQLCommandType.SELECT

    def test_select_with_cte(self) -> None:
        result = validate_sql("WITH active AS (SELECT * FROM users WHERE active = true) SELECT * FROM active")
        assert result == SQLCommandType.SELECT
