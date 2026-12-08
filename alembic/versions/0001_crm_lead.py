"""crm_lead 与 crm_lead_follow_up 初始表

Revision ID: 0001_crm_lead
Revises:
Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_crm_lead"
down_revision = None
branch_labels = None
depends_on = None

STATUSES = ("new", "assigned", "contacting", "qualified", "disqualified", "recycled", "converted")
SOURCES = ("website_form", "mini_program", "event", "referral", "other")

_STATUS_SQL = ", ".join(f"'{item}'" for item in STATUSES)
_SOURCE_SQL = ", ".join(f"'{item}'" for item in SOURCES)


def upgrade() -> None:
    op.create_table(
        "crm_lead",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("company_name_raw", sa.String(length=200), nullable=False),
        sa.Column("mobile", sa.String(length=20), nullable=True),
        sa.Column("mobile_raw", sa.String(length=40), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("initial_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="new"),
        sa.Column("owner_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_contacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("follow_up_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("qualified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disqualified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disqualified_reason", sa.String(length=32), nullable=True),
        sa.Column("recycled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"status IN ({_STATUS_SQL})", name="ck_crm_lead_status_valid"),
        sa.CheckConstraint(
            "initial_score >= 0 AND initial_score <= 100", name="ck_crm_lead_score_range"
        ),
        sa.CheckConstraint(f"source IN ({_SOURCE_SQL})", name="ck_crm_lead_source_valid"),
        sa.PrimaryKeyConstraint("id", name="pk_crm_lead"),
    )
    op.create_index("ix_crm_lead_org_status", "crm_lead", ["org_id", "status"])
    op.create_index("ix_crm_lead_owner", "crm_lead", ["owner_user_id"])
    op.create_index("ix_crm_lead_follow_up_due", "crm_lead", ["follow_up_due_at"])

    op.create_table(
        "crm_lead_follow_up",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("lead_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("from_status", sa.String(length=16), nullable=False),
        sa.Column("to_status", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["lead_id"],
            ["crm_lead.id"],
            name="fk_crm_lead_follow_up_lead",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_crm_lead_follow_up"),
    )
    op.create_index(
        "ix_crm_lead_follow_up_lead", "crm_lead_follow_up", ["lead_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_crm_lead_follow_up_lead", table_name="crm_lead_follow_up")
    op.drop_table("crm_lead_follow_up")
    op.drop_index("ix_crm_lead_follow_up_due", table_name="crm_lead")
    op.drop_index("ix_crm_lead_owner", table_name="crm_lead")
    op.drop_index("ix_crm_lead_org_status", table_name="crm_lead")
    op.drop_table("crm_lead")
