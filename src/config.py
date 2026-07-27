from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    postgres_host: str = field(default_factory=lambda: os.getenv("POSTGRES_HOST", "localhost"))
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_database: str = field(default_factory=lambda: os.getenv("POSTGRES_DATABASE", "postgres"))
    postgres_user: str = field(default_factory=lambda: os.getenv("POSTGRES_USER", "postgres"))
    postgres_password: str = field(default_factory=lambda: os.getenv("POSTGRES_PASSWORD", ""))
    postgres_min_connections: int = int(os.getenv("POSTGRES_MIN_CONNECTIONS", "1"))
    postgres_max_connections: int = int(os.getenv("POSTGRES_MAX_CONNECTIONS", "10"))

    read_only: bool = os.getenv("READ_ONLY", "true").lower() == "true"
    allow_write: bool = os.getenv("ALLOW_WRITE", "false").lower() == "true"
    max_rows: int = int(os.getenv("MAX_ROWS", "1000"))
    query_timeout: int = int(os.getenv("QUERY_TIMEOUT", "30"))
    rate_limit: int = int(os.getenv("RATE_LIMIT", "60"))
    rate_window: int = int(os.getenv("RATE_WINDOW", "60"))

    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    log_json: bool = os.getenv("LOG_JSON", "false").lower() == "true"

    cache_ttl: int = int(os.getenv("CACHE_TTL", "300"))
    retry_max_attempts: int = int(os.getenv("RETRY_MAX_ATTEMPTS", "3"))
    retry_base_delay: float = float(os.getenv("RETRY_BASE_DELAY", "1.0"))
    retry_max_delay: float = float(os.getenv("RETRY_MAX_DELAY", "10.0"))
    metrics_enabled: bool = os.getenv("METRICS_ENABLED", "true").lower() == "true"

    @property
    def dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_database}"
        )

    @property
    def is_read_only(self) -> bool:
        if self.allow_write:
            return False
        return self.read_only


settings = Settings()
