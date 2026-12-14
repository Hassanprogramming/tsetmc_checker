"""Shared settings. Environment-specific policies live in sibling modules."""

from typing import Any

from celery.schedules import crontab

from core.env import BASE_DIR, Environment
from core.logging import logging_config

env = Environment()
SECRET_KEY = env.django_secret_key.get_secret_value()
DEBUG = False
ALLOWED_HOSTS = env.allowed_hosts
API_DOCS_ENABLED = env.api_docs_enabled
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "corsheaders",
    "django_celery_beat",
    "core.apps.CoreConfig",
    "identity.apps.IdentityConfig",
    "market.apps.MarketConfig",
]
MIDDLEWARE = [
    "core.middleware.RequestContextMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "core.urls"
ASGI_APPLICATION = "core.asgi.application"
WSGI_APPLICATION = "core.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }
]
DATABASES: dict[str, Any] = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.postgres_db,
        "USER": env.postgres_user,
        "PASSWORD": env.postgres_password.get_secret_value(),
        "HOST": env.postgres_host,
        "PORT": env.postgres_port,
        "CONN_MAX_AGE": 0,
        "OPTIONS": {"connect_timeout": 5},
    }
}
REDIS_URL = env.redis_url.get_secret_value()
HEALTH_TIMEOUT_SECONDS = env.health_timeout_seconds
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "identity.User"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
LOGGING = logging_config(env.django_log_level)
APPEND_SLASH = False
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
CSRF_FAILURE_VIEW = "api.errors.csrf_failure"

MARKET_PROVIDER = env.market_provider
MARKET_FIXTURE_PATH = env.market_fixture_path
TSETMC_BASE_URL = env.tsetmc_base_url
TRADING_WEEKEND = frozenset(int(day) for day in env.trading_weekend.split(","))
TRADING_SESSION_ENDS = env.trading_session_ends
SNAPSHOT_RETENTION_DAYS = env.snapshot_retention_days
RANKING_CACHE_TTL = env.ranking_cache_ttl
JWT_SECRET_KEY = env.jwt_secret_key.get_secret_value()
JWT_ACCESS_TTL_SECONDS = env.jwt_access_ttl_seconds
JWT_REFRESH_TTL_SECONDS = env.jwt_refresh_ttl_seconds
CELERY_BROKER_URL = REDIS_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_RESULT_SERIALIZER = "json"
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_IGNORE_RESULT = True
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
CELERY_BEAT_SCHEDULE = {
    "market-ingest": {
        "task": "market.ingest_market_data",
        "schedule": env.ingest_interval_seconds,
        "options": {"expires": env.ingest_interval_seconds},
    },
    "market-retention": {
        "task": "market.prune_old_snapshots",
        "schedule": crontab(hour=2, minute=0),
    },
    "market-reconcile": {
        "task": "market.reconcile_daily_closing",
        "schedule": crontab(hour=18, minute=10),
    },
}
