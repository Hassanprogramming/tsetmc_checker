import os
import subprocess
import sys

import pytest
from django.conf import settings


def test_async_service_defaults() -> None:
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
    assert settings.DATABASES["default"]["CONN_MAX_AGE"] == 0
    assert settings.TIME_ZONE == "Asia/Tehran"
    assert settings.USE_TZ is True


@pytest.mark.parametrize(
    "overrides,valid",
    [
        ({}, True),
        ({"DJANGO_SECRET_KEY": ""}, False),
        ({"DJANGO_SECRET_KEY": "short"}, False),
        ({"DJANGO_SECRET_KEY": "django-insecure-" + "x" * 64}, False),
        ({"POSTGRES_PASSWORD": ""}, False),
        ({"POSTGRES_PASSWORD": "replace-with-a-random-database-password"}, False),
        ({"DJANGO_ALLOWED_HOSTS": "*"}, False),
        ({"DJANGO_ALLOWED_HOSTS": ""}, False),
    ],
)
def test_production_configuration_fails_closed(overrides: dict[str, str], valid: bool) -> None:
    environment = (
        os.environ
        | {
            "DJANGO_SECRET_KEY": "production-test-key-" + "x" * 64,
            "POSTGRES_PASSWORD": "production-test-password",
            "DJANGO_ALLOWED_HOSTS": "example.com",
        }
        | overrides
    )
    result = subprocess.run(
        [sys.executable, "-c", "import core.settings.production"],
        env=environment,
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert (result.returncode == 0) is valid
    if not valid:
        assert b"ImproperlyConfigured" in result.stderr


def test_development_docs_and_schema_are_served() -> None:
    program = """
import asyncio
import django
django.setup()
from django.test import AsyncClient
async def check_docs():
    client = AsyncClient()
    docs = await client.get('/api/v1/docs')
    assert docs.status_code == 200, docs.status_code
    assert b'SwaggerUIBundle' in docs.content
    schema = await client.get('/api/v1/openapi.json')
    assert schema.status_code == 200
    assert '/api/v1/health' in schema.json()['paths']
asyncio.run(check_docs())
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
        env=os.environ
        | {
            "DJANGO_SETTINGS_MODULE": "core.settings.development",
            "DJANGO_ALLOWED_HOSTS": "testserver",
        },
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode()
