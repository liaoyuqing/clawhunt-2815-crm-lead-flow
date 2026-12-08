"""线索领域服务：创建、读取、六个状态动作。

并发安全：所有动作先 SELECT ... FOR UPDATE 锁行，再按 crm.state.lead 的流转表校验，
因此同一线索的两个并发动作只会有一个成功，另一个拿到 409。
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import settings
from app.errors import CrmError
from app.models.lead import Lead, LeadFollowUp
from app.services.iam import PERM_LEAD_ASSIGN, Actor
from app.services.normalize import normalize_company_name, normalize_mobile
from crm.state.lead import IllegalTransition, LeadAction, LeadStatus, resolve
from crm.vocab import MOBILE_REQUIRED_SOURCES, DisqualifyReason, LeadSource


def to_uuid(value: Any) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise CrmError(
            "CRM_LEAD_VALIDATION_ERROR",
            "标识不是合法 UUID",
            status_code=422,
            details={"value": str(value)},
        ) from exc


def create_lead(session: Session, payload: Any, actor: Actor) -> Lead:
    company_name = normalize_company_name(payload.company_name)
    mobile = normalize_mobile(payload.mobile)
    source = LeadSource(payload.source)
    if source in MOBILE_REQUIRED_SOURCES and not mobile:
        raise CrmError(
            "CRM_LEAD_MOBILE_REQUIRED",
            f"source={source.value} 时 mobile 必填",
            status_code=422,
            details={"field": "mobile", "source": source.value},
        )

    now = utcnow()
    lead = Lead(
        id=uuid.uuid4(),
        org_id=to_uuid(payload.org_id),
        site_id=to_uuid(payload.site_id) if payload.site_id else None,
        company_name=company_name,
        company_name_raw=payload.company_name,
        mobile=mobile,
        mobile_raw=payload.mobile,
        source=source.value,
        initial_score=int(payload.initial_score),
        status=LeadStatus.NEW.value,
        created_at=now,
        created_by=actor.user_id,
        updated_at=now,
    )
    session.add(lead)
    session.commit()
    session.refresh(lead)
    return lead


def get_lead(
    session: Session, lead_id: Any, *, org_id: uuid.UUID | None = None, for_update: bool = False
) -> Lead:
    stmt = select(Lead).where(Lead.id == to_uuid(lead_id), Lead.deleted_at.is_(None))
    if org_id is not None:
        stmt = stmt.where(Lead.org_id == org_id)
    if for_update:
        stmt = stmt.with_for_update()
    lead = session.execute(stmt).scalar_one_or_none()
    if lead is None:
        raise CrmError(
            "CRM_LEAD_NOT_FOUND",
            "线索不存在或已删除",
            status_code=404,
            details={"lead_id": str(lead_id)},
        )
    return lead


def list_leads(
    session: Session,
    *,
    status: str | None = None,
    owner_user_id: Any = None,
    org_id: uuid.UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[int, list[Lead]]:
    from sqlalchemy import func

    conditions = [Lead.deleted_at.is_(None)]
    if status:
        conditions.append(Lead.status == status)
    if owner_user_id:
        conditions.append(Lead.owner_user_id == to_uuid(owner_user_id))
    if org_id is not None:
        conditions.append(Lead.org_id == org_id)
    total = session.execute(
        select(func.count()).select_from(Lead).where(*conditions)
    ).scalar_one()
    rows = (
        session.execute(
            select(Lead)
            .where(*conditions)
            .order_by(Lead.created_at.desc(), Lead.id)
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return int(total), list(rows)


def _authorize(action: LeadAction, lead: Lead, actor: Actor) -> None:
    """权限矩阵严格按订单原文：
    assign / reassign 只认 crm.lead.assign；contacted / qualify 认负责人或该权限。
    disqualify / recycle 原文未设权限约束，仅要求已认证身份。
    """

    if action in (LeadAction.ASSIGN, LeadAction.REASSIGN):
        if not actor.has(PERM_LEAD_ASSIGN):
            raise CrmError(
                "CRM_LEAD_PERMISSION_DENIED",
                "缺少 crm.lead.assign 权限",
                status_code=403,
                details={
                    "action": action.value,
                    "required_permission": PERM_LEAD_ASSIGN,
                    "actor_user_id": str(actor.user_id),
                },
            )
        return

    if action in (LeadAction.CONTACTED, LeadAction.QUALIFY):
        is_owner = lead.owner_user_id is not None and actor.user_id == lead.owner_user_id
        if not is_owner and not actor.has(PERM_LEAD_ASSIGN):
            raise CrmError(
                "CRM_LEAD_PERMISSION_DENIED",
                "只有当前负责人或持有 crm.lead.assign 权限者可执行该动作",
                status_code=403,
                details={
                    "action": action.value,
                    "required": "lead_owner or crm.lead.assign",
                    "owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
                    "actor_user_id": str(actor.user_id),
                },
            )


def _coerce_reason(reason: Any) -> DisqualifyReason:
    try:
        return DisqualifyReason(str(reason))
    except ValueError as exc:
        raise CrmError(
            "CRM_LEAD_DISQUALIFY_REASON_INVALID",
            "reason 不在 disqualify_reason 枚举内",
            status_code=422,
            details={
                "field": "reason",
                "allowed_reasons": [item.value for item in DisqualifyReason],
            },
        ) from exc


def apply_action(
    session: Session,
    lead: Lead,
    action: LeadAction,
    actor: Actor,
    *,
    owner_user_id: Any = None,
    reason: str | None = None,
    note: str | None = None,
) -> Lead:
    current = LeadStatus(lead.status)
    try:
        target = resolve(current, action)
    except IllegalTransition as exc:
        raise CrmError(
            "CRM_LEAD_INVALID_TRANSITION",
            "当前状态不允许该动作",
            status_code=409,
            details={
                "current_status": exc.current_status.value,
                "action": exc.action.value,
                "allowed_actions": [item.value for item in exc.allowed_actions],
            },
        ) from exc

    _authorize(action, lead, actor)

    now = utcnow()
    audit_note: str | None = None

    if action is LeadAction.ASSIGN:
        lead.owner_user_id = to_uuid(owner_user_id)
        lead.assigned_at = now
        lead.follow_up_due_at = now + timedelta(hours=settings.crm_lead_followup_hours)
        audit_note = f"负责人={lead.owner_user_id}"
    elif action is LeadAction.REASSIGN:
        if not reason or not str(reason).strip():
            raise CrmError(
                "CRM_LEAD_REASON_REQUIRED",
                "reassign 必须提供 reason",
                status_code=422,
                details={"field": "reason"},
            )
        lead.owner_user_id = to_uuid(owner_user_id)
        lead.follow_up_due_at = now + timedelta(hours=settings.crm_lead_followup_hours)
        audit_note = f"负责人={lead.owner_user_id}; 原因={str(reason).strip()}"
    elif action is LeadAction.CONTACTED:
        if lead.first_contacted_at is None:
            lead.first_contacted_at = now
        lead.follow_up_due_at = now + timedelta(
            hours=settings.crm_lead_next_followup_hours
        )
        audit_note = note
    elif action is LeadAction.QUALIFY:
        lead.qualified_at = now
    elif action is LeadAction.DISQUALIFY:
        parsed = _coerce_reason(reason)
        lead.disqualified_at = now
        lead.disqualified_reason = parsed.value
        audit_note = f"原因={parsed.value}"
    elif action is LeadAction.RECYCLE:
        lead.recycled_at = now
        lead.owner_user_id = None
        lead.follow_up_due_at = None

    lead.status = target.value
    lead.updated_at = now
    session.add(
        LeadFollowUp(
            id=uuid.uuid4(),
            org_id=lead.org_id,
            lead_id=lead.id,
            action=action.value,
            from_status=current.value,
            to_status=target.value,
            actor_user_id=actor.user_id,
            note=audit_note,
            created_at=now,
        )
    )
    session.commit()
    session.refresh(lead)
    return lead
