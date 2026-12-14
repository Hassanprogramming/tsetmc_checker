from typing import cast

from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from pydantic import Field

from core.container import build_authentication
from identity.domain.entities import User

router = Router(tags=["auth"])


class LoginRequest(Schema):
    username: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=1024, repr=False)


class RefreshRequest(Schema):
    refresh: str = Field(min_length=1, max_length=8192, repr=False)


class TokensResponse(Schema):
    access: str = Field(repr=False)
    refresh: str = Field(repr=False)


class UserResponse(Schema):
    id: int
    username: str
    is_active: bool


@router.post("/login", response=TokensResponse, auth=None)
async def login(
    request: HttpRequest, payload: LoginRequest, response: HttpResponse
) -> TokensResponse:
    pair = await build_authentication().login(payload.username, payload.password)
    response["Cache-Control"] = "no-store"
    return TokensResponse(access=pair.access, refresh=pair.refresh)


@router.post("/refresh", response=TokensResponse, auth=None)
async def refresh(
    request: HttpRequest, payload: RefreshRequest, response: HttpResponse
) -> TokensResponse:
    pair = await build_authentication().refresh(payload.refresh)
    response["Cache-Control"] = "no-store"
    return TokensResponse(access=pair.access, refresh=pair.refresh)


@router.post("/logout", response={204: None})
async def logout(request: HttpRequest) -> HttpResponse:
    token = request.headers["Authorization"].split()[1]
    await build_authentication().logout(token)
    return HttpResponse(status=204, headers={"Cache-Control": "no-store"})


@router.get("/me", response=UserResponse)
async def me(request: HttpRequest) -> UserResponse:
    attribute = "auth"
    user = cast(User, getattr(request, attribute))
    assert user.id is not None
    return UserResponse(id=user.id, username=user.username, is_active=user.is_active)
