"""Local development only. Production never inherits these defaults."""

from core.settings.base import *  # noqa: F403
from core.settings.base import SECRET_KEY

DEBUG = True
SECRET_KEY = SECRET_KEY or "django-insecure-local-development-only-do-not-use-in-production"
