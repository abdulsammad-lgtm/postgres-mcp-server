from __future__ import annotations

from src.database import MetricsCollector, SchemaCache


class TestMetricsCollector:
    def test_initial_metrics(self) -> None:
        m = MetricsCollector()
        metrics = m.get_metrics()
        assert metrics.total_queries == 0
        assert metrics.total_selects == 0
        assert metrics.total_writes == 0
        assert metrics.total_errors == 0

    def test_record_select(self) -> None:
        m = MetricsCollector()
        m.record_query("SELECT", 0.5)
        metrics = m.get_metrics()
        assert metrics.total_queries == 1
        assert metrics.total_selects == 1
        assert metrics.total_writes == 0

    def test_record_write(self) -> None:
        m = MetricsCollector()
        m.record_query("INSERT", 0.3)
        metrics = m.get_metrics()
        assert metrics.total_queries == 1
        assert metrics.total_selects == 0
        assert metrics.total_writes == 1

    def test_record_error(self) -> None:
        m = MetricsCollector()
        m.record_error()
        metrics = m.get_metrics()
        assert metrics.total_errors == 1

    def test_record_security_violation(self) -> None:
        m = MetricsCollector()
        m.record_security_violation()
        metrics = m.get_metrics()
        assert metrics.total_security_violations == 1

    def test_average_execution_time(self) -> None:
        m = MetricsCollector()
        m.record_query("SELECT", 1.0)
        m.record_query("SELECT", 2.0)
        metrics = m.get_metrics()
        assert metrics.average_execution_time_ms == 1500.0

    def test_multiple_records(self) -> None:
        m = MetricsCollector()
        for _ in range(10):
            m.record_query("SELECT", 0.1)
        for _ in range(5):
            m.record_query("INSERT", 0.2)
        m.record_error()
        metrics = m.get_metrics()
        assert metrics.total_queries == 15
        assert metrics.total_selects == 10
        assert metrics.total_writes == 5
        assert metrics.total_errors == 1

    def test_uptime(self) -> None:
        m = MetricsCollector()
        metrics = m.get_metrics()
        assert metrics.uptime_seconds >= 0


class TestSchemaCache:
    def test_set_and_get(self) -> None:
        cache = SchemaCache(ttl=300)
        cache.set("key1", "value1")
        assert cache.get("key1") == "value1"

    def test_get_missing(self) -> None:
        cache = SchemaCache(ttl=300)
        assert cache.get("nonexistent") is None

    def test_get_expired(self) -> None:
        cache = SchemaCache(ttl=0)
        cache.set("key1", "value1")
        import time
        time.sleep(0.01)
        assert cache.get("key1") is None

    def test_invalidate_key(self) -> None:
        cache = SchemaCache(ttl=300)
        cache.set("key1", "value1")
        cache.invalidate("key1")
        assert cache.get("key1") is None

    def test_invalidate_all(self) -> None:
        cache = SchemaCache(ttl=300)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.invalidate()
        assert cache.get("key1") is None
        assert cache.get("key2") is None

    def test_cache_max_size(self) -> None:
        cache = SchemaCache(ttl=300)
        for i in range(1500):
            cache.set(f"key{i}", f"value{i}")
        assert cache.get("key0") is None
        assert cache.get("key1400") is not None
