"""Production defaults; TLS will terminate at the deployment's reverse proxy."""

from django.core.exceptions import ImproperlyConfigured

from core.settings.base import *  # noqa: F403
from core.settings.base import ALLOWED_HOSTS, SECRET_KEY, env

if (
    len(SECRET_KEY) < 50
    or SECRET_KEY.startswith("django-insecure-")
    or "replace-with" in SECRET_KEY
):
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY to a random secret of at least 50 characters")
if not env.postgres_password.get_secret_value() or "replace-with" in (
    env.postgres_password.get_secret_value()
):
    raise ImproperlyConfigured("Set POSTGRES_PASSWORD to a non-placeholder password")
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set explicit DJANGO_ALLOWED_HOSTS in production")

DEBUG = False
API_DOCS_ENABLED = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# Enable redirects and trusted proxy headers with the later Nginx/TLS phase.
SECURE_SSL_REDIRECT = False
