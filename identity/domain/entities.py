import re
from dataclasses import dataclass, field

from core.domain.errors import DomainValidationError


@dataclass(frozen=True, slots=True, kw_only=True)
class User:
    username: str
    password_hash: str = field(repr=False)
    is_active: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.username, str) or not re.fullmatch(
            r"[\w.@+-]{1,150}", self.username
        ):
            raise DomainValidationError("username must contain 1-150 valid username characters")
        if not isinstance(self.password_hash, str) or not 1 <= len(self.password_hash) <= 128:
            raise DomainValidationError("password_hash must contain 1-128 characters")
        if self.id is not None and (type(self.id) is not int or not 1 <= self.id <= 2**63 - 1):
            raise DomainValidationError("id must be a positive bigint or None")
        if type(self.is_active) is not bool:
            raise DomainValidationError("is_active must be a bool")
