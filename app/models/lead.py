"""线索与跟进记录表。

通用约定字段：id(UUID) / org_id / site_id / created_at / created_by / updated_at / deleted_at。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.clock import utcnow
from app.models.base import Base
from crm.state.lead import LeadStatus
from crm.vocab import DisqualifyReason, LeadSource

_STATUS_VALUES = ", ".join(f"'{item.value}'" for item in LeadStatus)
_SOURCE_VALUES = ", ".join(f"'{item.value}'" for item in LeadSource)
_REASON_VALUES = ", ".join(f"'{item.value}'" for item in DisqualifyReason)


class Lead(Base):
    __tablename__ = "crm_lead"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="ck_crm_lead_status_valid"),
        CheckConstraint(
            "initial_score >= 0 AND initial_score <= 100",
            name="ck_crm_lead_score_range",
        ),
        CheckConstraint(f"source IN ({_SOURCE_VALUES})", name="ck_crm_lead_source_valid"),
        Index("ix_crm_lead_org_status", "org_id", "status"),
        Index("ix_crm_lead_owner", "owner_user_id"),
        Index("ix_crm_lead_follow_up_due", "follow_up_due_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    company_name_raw: Mapped[str] = mapped_column(String(200), nullable=False)
    mobile: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mobile_raw: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    initial_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=LeadStatus.NEW.value
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_contacted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    follow_up_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    qualified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disqualified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    disqualified_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recycled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    follow_ups: Mapped[list["LeadFollowUp"]] = relationship(
        back_populates="lead", cascade="all, delete-orphan", lazy="selectin"
    )


class LeadFollowUp(Base):
    __tablename__ = "crm_lead_follow_up"
    __table_args__ = (
        Index("ix_crm_lead_follow_up_lead", "lead_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("crm_lead.id", ondelete="CASCADE", name="fk_crm_lead_follow_up_lead"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    from_status: Mapped[str] = mapped_column(String(16), nullable=False)
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    lead: Mapped[Lead] = relationship(back_populates="follow_ups")
