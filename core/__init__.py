"""Service configuration and shared infrastructure."""
"""Core application package."""

from core.celery import app as celery_app


__all__ = ("celery_app",)