import hashlib
import hmac
from typing import Any
from uuid import UUID


COOKIE = "vn_user"


def sign_user(user_id: UUID, secret: str) -> str:
    raw = str(user_id)
    mac = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{mac}"


def read_user(value: str, secret: str) -> UUID | None:
    raw, separator, mac = value.rpartition(".")
    if not separator or not raw or not mac:
        return None
    expected = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, mac):
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


def cookie_header(user_id: UUID, secret: str) -> bytes:
    value = sign_user(user_id, secret)
    return f"{COOKIE}={value}; HttpOnly; Path=/; Max-Age=31536000; SameSite=Lax".encode()


class NewUserCookieMiddleware:
    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_cookie(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                token = scope.get("vn_set_cookie")
                if isinstance(token, bytes):
                    headers = list(message.get("headers") or [])
                    headers.append((b"set-cookie", token))
                    message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, send_with_cookie)
