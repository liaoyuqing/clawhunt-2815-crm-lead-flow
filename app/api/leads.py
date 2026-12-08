"""线索接口：创建、详情、列表与 6 个状态动作。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_db, rate_limit
from app.errors import CrmError
from app.models.lead import Lead, LeadFollowUp
from app.schemas.lead import (
    AssignRequest,
    ContactedRequest,
    DisqualifyRequest,
    LeadCreate,
    LeadDetail,
    LeadList,
    LeadOut,
    ReassignRequest,
    build_detail,
)
from app.services import lead_flow
from app.services.iam import Actor, resolve_org_scope
from crm.state.lead import LeadAction

router = APIRouter(prefix="/leads", tags=["crm-lead"])


def _detail(session: Session, lead: Lead) -> LeadDetail:
    rows = (
        session.execute(
            select(LeadFollowUp)
            .where(LeadFollowUp.lead_id == lead.id)
            .order_by(LeadFollowUp.created_at, LeadFollowUp.id)
        )
        .scalars()
        .all()
    )
    return build_detail(lead, list(rows))


@router.post("", response_model=LeadDetail, status_code=201)
def create_lead(
    payload: LeadCreate,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.create_lead(session, payload, actor)
    return _detail(session, lead)


@router.get("", response_model=LeadList)
def list_leads(
    request: Request,
    status: str | None = Query(default=None),
    owner_user_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> LeadList:
    total, rows = lead_flow.list_leads(
        session,
        status=status,
        owner_user_id=owner_user_id,
        org_id=resolve_org_scope(request),
        limit=limit,
        offset=offset,
    )
    return LeadList(total=total, items=[LeadOut.model_validate(row) for row in rows])


@router.get("/{lead_id}", response_model=LeadDetail)
def read_lead(
    lead_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> LeadDetail:
    lead = lead_flow.get_lead(session, lead_id, org_id=resolve_org_scope(request))
    return _detail(session, lead)


@router.post("/{lead_id}/assign", response_model=LeadDetail)
def assign_lead(
    lead_id: uuid.UUID,
    payload: AssignRequest,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.get_lead(
        session, lead_id, org_id=resolve_org_scope(request), for_update=True
    )
    lead = lead_flow.apply_action(
        session, lead, LeadAction.ASSIGN, actor, owner_user_id=payload.owner_user_id
    )
    return _detail(session, lead)


@router.post("/{lead_id}/reassign", response_model=LeadDetail)
def reassign_lead(
    lead_id: uuid.UUID,
    payload: ReassignRequest,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.get_lead(
        session, lead_id, org_id=resolve_org_scope(request), for_update=True
    )
    lead = lead_flow.apply_action(
        session,
        lead,
        LeadAction.REASSIGN,
        actor,
        owner_user_id=payload.owner_user_id,
        reason=payload.reason,
    )
    return _detail(session, lead)


@router.post("/{lead_id}/contacted", response_model=LeadDetail)
def contacted_lead(
    lead_id: uuid.UUID,
    payload: ContactedRequest,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.get_lead(
        session, lead_id, org_id=resolve_org_scope(request), for_update=True
    )
    lead = lead_flow.apply_action(
        session, lead, LeadAction.CONTACTED, actor, note=payload.note
    )
    return _detail(session, lead)


@router.post("/{lead_id}/qualify", response_model=LeadDetail)
def qualify_lead(
    lead_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.get_lead(
        session, lead_id, org_id=resolve_org_scope(request), for_update=True
    )
    lead = lead_flow.apply_action(session, lead, LeadAction.QUALIFY, actor)
    return _detail(session, lead)


@router.post("/{lead_id}/disqualify", response_model=LeadDetail)
def disqualify_lead(
    lead_id: uuid.UUID,
    payload: DisqualifyRequest,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.get_lead(
        session, lead_id, org_id=resolve_org_scope(request), for_update=True
    )
    lead = lead_flow.apply_action(
        session, lead, LeadAction.DISQUALIFY, actor, reason=payload.reason
    )
    return _detail(session, lead)


@router.post("/{lead_id}/recycle", response_model=LeadDetail)
def recycle_lead(
    lead_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    _: None = Depends(rate_limit),
) -> LeadDetail:
    lead = lead_flow.get_lead(
        session, lead_id, org_id=resolve_org_scope(request), for_update=True
    )
    lead = lead_flow.apply_action(session, lead, LeadAction.RECYCLE, actor)
    return _detail(session, lead)
