from asgiref.sync import sync_to_async
from django.contrib.auth.hashers import check_password, make_password


class DjangoPasswordVerifier:
    async def verify(self, password: str, encoded: str | None) -> bool:
        def verify() -> bool:
            if encoded is None:
                make_password(password)
                return False
            return check_password(password, encoded)

        return await sync_to_async(verify, thread_sensitive=False)()
