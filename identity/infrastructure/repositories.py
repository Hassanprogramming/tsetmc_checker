from django.db import IntegrityError

from core.domain.errors import EntityConflict, EntityNotFound
from identity.domain.entities import User
from identity.models import User as UserModel


def to_user(model: UserModel) -> User:
    return User(
        id=model.pk,
        username=model.username,
        password_hash=model.password,
        is_active=model.is_active,
    )


class DjangoUserRepository:
    async def create(self, user: User) -> User:
        try:
            model = await UserModel.objects.acreate(
                username=user.username, password=user.password_hash, is_active=user.is_active
            )
        except IntegrityError as exc:
            raise EntityConflict("User username already exists") from exc
        return to_user(model)

    async def get(self, user_id: int) -> User:
        try:
            return to_user(await UserModel.objects.aget(pk=user_id))
        except UserModel.DoesNotExist as exc:
            raise EntityNotFound("User does not exist") from exc

    async def get_by_username(self, username: str) -> User:
        try:
            return to_user(await UserModel.objects.aget(username=username))
        except UserModel.DoesNotExist as exc:
            raise EntityNotFound("User does not exist") from exc
