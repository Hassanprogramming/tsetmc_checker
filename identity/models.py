"""Establish a swappable user model before authentication is implemented."""

from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Django's full user implementation, owned by the identity application."""
