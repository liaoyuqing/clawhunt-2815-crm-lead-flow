"""FastAPI 依赖：会话、身份、限流。"""

from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.services.iam import Actor, resolve_actor
from app.services.ratelimit import limiter


def get_db() -> Session:
    yield from get_session()


def get_actor(request: Request) -> Actor:
    return resolve_actor(request)


def rate_limit(request: Request, actor: Actor = Depends(get_actor)) -> None:
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    limiter.check(f"{actor.user_id}:{request.method}:{path}")
