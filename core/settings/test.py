"""Unit tests are hermetic; integration tests opt into external services."""

from core.settings.base import *  # noqa: F403

SECRET_KEY = "test-only-key-with-no-production-use"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
