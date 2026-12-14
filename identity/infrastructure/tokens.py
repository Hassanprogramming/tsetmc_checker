import re
from dataclasses import asdict

import jwt

from core.domain.clock import Clock
from core.domain.errors import Unauthorized
from identity.domain.tokens import TokenClaims, TokenType


class JWTCodec:
    def __init__(self, secret: str, clock: Clock) -> None:
        if len(secret) < 32:
            raise ValueError("JWT signing key must contain at least 32 characters")
        self._secret, self.clock = secret, clock

    def encode(self, claims: TokenClaims) -> str:
        return jwt.encode(asdict(claims), self._secret, algorithm="HS256")

    def decode(self, token: str, expected_type: TokenType) -> TokenClaims:
        if not 1 <= len(token) <= 8192:
            raise Unauthorized("Invalid token")
        try:
            data = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                options={
                    "require": ["sub", "exp", "iat", "jti", "sid", "type"],
                    "verify_exp": False,
                    "verify_iat": False,
                },
            )
            now = int(self.clock.now().timestamp())
            if (
                not isinstance(data["sub"], str)
                or not re.fullmatch(r"[0-9]{1,19}", data["sub"])
                or not 1 <= int(data["sub"]) <= 2**63 - 1
                or type(data["exp"]) is not int
                or type(data["iat"]) is not int
                or not data["iat"] <= now < data["exp"]
                or data["type"] != expected_type
                or not all(
                    isinstance(data[key], str) and re.fullmatch(r"[a-f0-9]{32}", data[key])
                    for key in ("jti", "sid")
                )
            ):
                raise ValueError("Invalid claims")
            return TokenClaims(
                data["sub"], data["exp"], data["iat"], data["jti"], data["sid"], expected_type
            )
        except (jwt.PyJWTError, TypeError, ValueError, KeyError) as exc:
            raise Unauthorized("Invalid token") from exc
