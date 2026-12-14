"""Typed configuration; process variables take precedence over .env."""

from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    django_secret_key: SecretStr = SecretStr("")
    django_allowed_hosts: str = "localhost,127.0.0.1,[::1]"
    django_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    api_docs_enabled: bool = False
    postgres_db: str = "arman_sarmaye"
    postgres_user: str = "arman"
    postgres_password: SecretStr = SecretStr("")
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")
    health_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    market_provider: Literal["tsetmc", "fixture"] = "tsetmc"
    market_fixture_path: Path = BASE_DIR / "tests/fixtures/market_watch.json"
    tsetmc_base_url: str = "https://cdn.tsetmc.com/api"
    ingest_interval_seconds: int = Field(default=30, ge=10, le=3600)
    snapshot_retention_days: int = Field(default=7, ge=1)
    trading_weekend: str = "3,4"
    trading_session_ends: dict[str, str] = {"300": "12:30", "305": "18:00"}
    ranking_cache_ttl: int = Field(default=60, ge=1)
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_access_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    jwt_refresh_ttl_seconds: int = Field(default=86400, ge=3601, le=2592000)

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_key(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if secret and len(secret) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
        return value

    @field_validator("trading_weekend")
    @classmethod
    def validate_weekend(cls, value: str) -> str:
        if not value or any(part not in {str(n) for n in range(7)} for part in value.split(",")):
            raise ValueError("TRADING_WEEKEND must contain weekday numbers 0-6")
        return value

    @field_validator("trading_session_ends")
    @classmethod
    def validate_sessions(cls, value: dict[str, str]) -> dict[str, str]:
        from datetime import time

        for end in value.values():
            time.fromisoformat(end)
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: SecretStr) -> SecretStr:
        parsed = urlparse(value.get_secret_value())
        if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname:
            raise ValueError("REDIS_URL must be a redis:// or rediss:// URL with a host")
        return value

    @property
    def allowed_hosts(self) -> list[str]:
        return [host.strip() for host in self.django_allowed_hosts.split(",") if host.strip()]
