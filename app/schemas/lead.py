"""线索接口的请求/响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from crm.state.lead import allowed_actions
from crm.vocab import LeadSource


class LeadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    org_id: UUID
    site_id: UUID | None = None
    company_name: str = Field(min_length=1, max_length=200)
    mobile: str | None = Field(default=None, max_length=40)
    source: LeadSource
    initial_score: int = Field(default=0, ge=0, le=100, strict=True)

    @field_validator("initial_score", mode="before")
    @classmethod
    def _reject_bool(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("initial_score 必须是 0-100 的整数")
        return value


class AssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_user_id: UUID


class ReassignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_user_id: UUID
    reason: str = Field(min_length=1, max_length=200)


class ContactedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=2000)


class DisqualifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=32)


class FollowUpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    action: str
    from_status: str
    to_status: str
    actor_user_id: UUID | None
    note: str | None
    created_at: datetime


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    site_id: UUID | None
    company_name: str
    company_name_raw: str
    mobile: str | None
    mobile_raw: str | None
    source: str
    initial_score: int
    status: str
    owner_user_id: UUID | None
    assigned_at: datetime | None
    first_contacted_at: datetime | None
    follow_up_due_at: datetime | None
    qualified_at: datetime | None
    disqualified_at: datetime | None
    disqualified_reason: str | None
    recycled_at: datetime | None
    converted_at: datetime | None
    created_at: datetime
    created_by: UUID | None
    updated_at: datetime


class LeadDetail(LeadOut):
    allowed_actions: list[str] = Field(default_factory=list)
    follow_ups: list[FollowUpOut] = Field(default_factory=list)


class LeadList(BaseModel):
    total: int
    items: list[LeadOut]


def build_detail(lead: Any, follow_ups: list[Any]) -> LeadDetail:
    base = LeadOut.model_validate(lead)
    return LeadDetail(
        **base.model_dump(),
        allowed_actions=[item.value for item in allowed_actions(lead.status)],
        follow_ups=[FollowUpOut.model_validate(item) for item in follow_ups],
    )
