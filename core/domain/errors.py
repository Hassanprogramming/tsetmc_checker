"""Errors shared by domain contracts; no infrastructure dependencies."""


class DomainError(Exception):
    """Base application-facing domain failure."""


class DomainValidationError(DomainError, ValueError):
    """A value cannot be represented by the domain."""


class EntityNotFound(DomainError):
    """A requested entity or required reference does not exist."""


class EntityConflict(DomainError):
    """An entity with the same unique identity already exists."""


class ProviderError(DomainError):
    """A provider response is unusable; retrying unchanged data will not help."""


class TransientProviderError(ProviderError):
    """A network failure or upstream server error can be retried."""


class CacheUnavailable(DomainError):
    """A cache operation failed transiently."""
