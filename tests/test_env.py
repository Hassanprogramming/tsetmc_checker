from pathlib import Path

import pytest
from pydantic import ValidationError

from core.env import Environment


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Environment.model_config, "env_file", None)
    for name in Environment.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def test_process_environment_overrides_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("POSTGRES_HOST=from-file\n", encoding="utf-8")
    monkeypatch.setitem(Environment.model_config, "env_file", dotenv)
    monkeypatch.setenv("POSTGRES_HOST", "from-process")
    assert Environment().postgres_host == "from-process"


def test_allowed_hosts_are_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", " localhost, ,example.com ")
    assert Environment().allowed_hosts == ["localhost", "example.com"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("POSTGRES_PORT", "0"),
        ("POSTGRES_PORT", "65536"),
        ("HEALTH_TIMEOUT_SECONDS", "0"),
        ("HEALTH_TIMEOUT_SECONDS", "31"),
        ("REDIS_URL", "http://localhost"),
        ("DJANGO_LOG_LEVEL", "invalid"),
    ],
)
def test_invalid_environment_is_rejected(
    key: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        Environment()


def test_secret_values_are_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "do-not-log-this")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "keep-this-private")
    config = Environment()
    assert "do-not-log-this" not in repr(config)
    assert "keep-this-private" not in repr(config)
