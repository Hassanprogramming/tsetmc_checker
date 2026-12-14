from dataclasses import dataclass, field
from typing import Literal

type TokenType = Literal["access", "refresh"]


@dataclass(frozen=True, slots=True)
class TokenClaims:
    sub: str
    exp: int
    iat: int
    jti: str
    sid: str
    type: TokenType


@dataclass(frozen=True, slots=True)
class TokenPair:
    access: str = field(repr=False)
    refresh: str = field(repr=False)
