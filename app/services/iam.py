"""身份与权限：S2-IAM 未就绪时的接口桩。

真实部署由网关注入 X-Actor-Id / X-Actor-Permissions 并在入口剥离外部同名头；
口径与 S2-IAM 保持一致：X-Actor-Id 为用户 UUID，X-Actor-Permissions 为逗号分隔权限码。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from fastapi import Request

from app.errors import CrmError

PERM_LEAD_ASSIGN = "crm.lead.assign"

STUB_HEADER_ACTOR = "X-Actor-Id"
STUB_HEADER_PERMISSIONS = "X-Actor-Permissions"
STUB_HEADER_ORG = "X-Org-Id"


@dataclass(frozen=True)
class Actor:
    user_id: UUID
    permissions: frozenset[str] = field(default_factory=frozenset)

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def resolve_actor(request: Request) -> Actor:
    """从请求头解析调用者；缺失或格式非法一律 401。"""

    raw_id = (request.headers.get(STUB_HEADER_ACTOR) or "").strip()
    if not raw_id:
        raise CrmError(
            "CRM_LEAD_UNAUTHENTICATED",
            f"缺少身份头 {STUB_HEADER_ACTOR}",
            status_code=401,
            details={"headers": [STUB_HEADER_ACTOR, STUB_HEADER_PERMISSIONS]},
        )
    try:
        user_id = UUID(raw_id)
    except ValueError as exc:
        raise CrmError(
            "CRM_LEAD_UNAUTHENTICATED",
            f"{STUB_HEADER_ACTOR} 不是合法 UUID",
            status_code=401,
            details={"header": STUB_HEADER_ACTOR},
        ) from exc

    raw_perms = request.headers.get(STUB_HEADER_PERMISSIONS) or ""
    permissions = frozenset(
        item.strip().lower() for item in raw_perms.split(",") if item.strip()
    )
    return Actor(user_id=user_id, permissions=permissions)


def resolve_org_scope(request: Request) -> UUID | None:
    """可选的租户头：带了就按 org 过滤，不带则不做租户收敛。"""

    raw = (request.headers.get(STUB_HEADER_ORG) or "").strip()
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError as exc:
        raise CrmError(
            "CRM_LEAD_BAD_ORG_SCOPE",
            f"{STUB_HEADER_ORG} 不是合法 UUID",
            status_code=400,
            details={"header": STUB_HEADER_ORG},
        ) from exc
