"""Серверные ограничения внешней роли «заказчик».

Скрытая навигация — не защита. Заказчику разрешён только его РКС-контур:
регистрация, «Выполнение» (только чтение), отчёт/фото своих заданий и базовые
действия сессии. Остальные API возвращают 403.
"""
from __future__ import annotations

import json
import re

from litestar.middleware import AbstractMiddleware
from sqlalchemy import select as sa_select

from data.config import async_session_factory
from data.models import User

CUSTOMER_ROLE = "заказчик"

_ALLOWED: dict[str, set[str]] = {
    "/api/login": {"POST"},
    "/api/logout": {"POST"},
    "/api/me": {"GET"},
    "/api/change-password": {"POST"},
    "/api/user/settings": {"GET", "POST"},
    "/api/users/search": {"GET"},
    "/api/rks/uploads": {"GET", "POST"},
    "/api/rks/uploads/export": {"GET"},
    "/api/rks/uploads/readings": {"GET"},
    "/api/rks/execution": {"GET"},
    "/api/rks/options": {"GET"},
}
_ALLOWED_PATTERNS = (
    re.compile(r"^/api/rks/tasks/[^/]+/report$"),
    re.compile(r"^/api/rks/tasks/[^/]+/photos$"),
    re.compile(r"^/api/rks/photos/\d+$"),
)


def _allowed(method: str, path: str) -> bool:
    if method == "OPTIONS":
        return True
    methods = _ALLOWED.get(path)
    if methods is not None and method in methods:
        return True
    return method == "GET" and any(p.match(path) for p in _ALLOWED_PATTERNS)


class CustomerAccessMiddleware(AbstractMiddleware):
    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        session = scope.get("session") or {}
        role = session.get("role")
        if not role and session.get("user_id"):
            async with async_session_factory() as db_session:
                role = (await db_session.execute(
                    sa_select(User.role).where(User.id == session.get("user_id"))
                )).scalar_one_or_none()
            if role:
                session["role"] = role

        if role == CUSTOMER_ROLE:
            path = scope.get("path") or ""
            method = (scope.get("method") or "GET").upper()
            if path.startswith("/api/") and not _allowed(method, path):
                body = json.dumps({"error": "Доступ к разделу запрещён"}, ensure_ascii=False).encode("utf-8")
                await send({
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json; charset=utf-8"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                })
                await send({"type": "http.response.body", "body": body})
                return

        await self.app(scope, receive, send)
