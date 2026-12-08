"""测试共用常量、造数与请求助手。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.db import SessionLocal
from app.models import Lead
from app.services.iam import PERM_LEAD_ASSIGN, Actor
from crm.state.lead import LeadAction, LeadStatus

ORG_ID = UUID("0b6a1f7e-1111-4a11-8a11-1a1a1a1a1a1a")
ADMIN_ID = UUID("a0000000-0000-4000-8000-000000000001")
OWNER_ID = UUID("a0000000-0000-4000-8000-000000000002")
OTHER_ID = UUID("a0000000-0000-4000-8000-000000000003")
SECOND_OWNER_ID = UUID("a0000000-0000-4000-8000-000000000004")

ADMIN_HEADERS = {"X-Actor-Id": str(ADMIN_ID), "X-Actor-Permissions": PERM_LEAD_ASSIGN}
OWNER_HEADERS = {"X-Actor-Id": str(OWNER_ID)}
OTHER_HEADERS = {"X-Actor-Id": str(OTHER_ID)}

SEED_TIME = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)

DEFAULT_LEAD = {
    "org_id": str(ORG_ID),
    "company_name": "示例科技（北京）有限公司",
    "mobile": "+86 138-0000-0001",
    "source": "website_form",
    "initial_score": 60,
}

ACTION_BODIES: dict[LeadAction, dict | None] = {
    LeadAction.ASSIGN: {"owner_user_id": str(OWNER_ID)},
    LeadAction.REASSIGN: {"owner_user_id": str(SECOND_OWNER_ID), "reason": "区域调整"},
    LeadAction.CONTACTED: {"note": "电话沟通：客户希望下周上门"},
    LeadAction.QUALIFY: None,
    LeadAction.DISQUALIFY: {"reason": "no_budget"},
    LeadAction.RECYCLE: None,
}


def admin_actor() -> Actor:
    return Actor(user_id=ADMIN_ID, permissions=frozenset({PERM_LEAD_ASSIGN}))


def owner_actor() -> Actor:
    return Actor(user_id=OWNER_ID, permissions=frozenset())


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def make_lead(status: str | LeadStatus = LeadStatus.NEW, *, owner_id: UUID | None = None) -> UUID:
    """直接落库造一条指定状态的线索（状态流转用例的起点）。"""

    status = LeadStatus(status)
    owner = owner_id
    if owner is None and status in (
        LeadStatus.ASSIGNED,
        LeadStatus.CONTACTING,
        LeadStatus.QUALIFIED,
    ):
        owner = OWNER_ID

    lead = Lead(
        id=uuid.uuid4(),
        org_id=ORG_ID,
        site_id=None,
        company_name="示例科技(北京)有限公司",
        company_name_raw="示例科技（北京）有限公司",
        mobile="13800000001",
        mobile_raw="+86 138-0000-0001",
        source="website_form",
        initial_score=60,
        status=status.value,
        owner_user_id=owner,
        created_at=SEED_TIME,
        created_by=ADMIN_ID,
        updated_at=SEED_TIME,
    )
    if status in (LeadStatus.ASSIGNED, LeadStatus.CONTACTING, LeadStatus.QUALIFIED):
        lead.assigned_at = SEED_TIME
        lead.follow_up_due_at = SEED_TIME + timedelta(hours=24)
    if status in (LeadStatus.CONTACTING, LeadStatus.QUALIFIED):
        lead.first_contacted_at = SEED_TIME + timedelta(hours=2)
    if status is LeadStatus.QUALIFIED:
        lead.qualified_at = SEED_TIME + timedelta(hours=3)
    if status is LeadStatus.DISQUALIFIED:
        lead.disqualified_at = SEED_TIME + timedelta(hours=1)
        lead.disqualified_reason = "no_budget"
    if status is LeadStatus.RECYCLED:
        lead.recycled_at = SEED_TIME + timedelta(hours=5)
        lead.owner_user_id = None
        lead.follow_up_due_at = None
    if status is LeadStatus.CONVERTED:
        lead.converted_at = SEED_TIME + timedelta(hours=6)

    session = SessionLocal()
    try:
        session.add(lead)
        session.commit()
    finally:
        session.close()
    return lead.id


def create_lead(client, **overrides):
    payload = {**DEFAULT_LEAD, **overrides}
    response = client.post("/api/crm/leads", json=payload, headers=ADMIN_HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def call_action(client, lead_id, action: LeadAction, headers=None):
    body = ACTION_BODIES[action]
    url = f"/api/crm/leads/{lead_id}/{action.value}"
    if body is None:
        return client.post(url, headers=headers or ADMIN_HEADERS)
    return client.post(url, json=body, headers=headers or ADMIN_HEADERS)
