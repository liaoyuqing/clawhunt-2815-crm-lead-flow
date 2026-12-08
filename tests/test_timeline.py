"""AC2 / AC3：冻结时间下的跟进时限与退回公海清空。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from freezegun import freeze_time
from sqlalchemy import text

from app.config import settings
from app.db import engine
from tests.support import (
    ADMIN_HEADERS,
    OWNER_ID,
    call_action,
    create_lead,
    make_lead,
    parse_dt,
)
from crm.state.lead import LeadAction, LeadStatus

T0 = "2026-01-05T09:00:00Z"


def test_assign_sets_follow_up_due_to_now_plus_24h(client) -> None:
    with freeze_time(T0):
        lead = create_lead(client)
        response = client.post(
            f"/api/crm/leads/{lead['id']}/assign",
            json={"owner_user_id": str(OWNER_ID)},
            headers=ADMIN_HEADERS,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "assigned"
    assert parse_dt(body["assigned_at"]) == datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
    assert parse_dt(body["follow_up_due_at"]) == datetime(
        2026, 1, 6, 9, 0, tzinfo=timezone.utc
    )
    assert parse_dt(body["follow_up_due_at"]) - parse_dt(body["assigned_at"]) == timedelta(hours=24)


def test_contacted_extends_follow_up_due_to_72h(client) -> None:
    with freeze_time(T0):
        lead = create_lead(client)
        client.post(
            f"/api/crm/leads/{lead['id']}/assign",
            json={"owner_user_id": str(OWNER_ID)},
            headers=ADMIN_HEADERS,
        )

    with freeze_time("2026-01-06T10:30:00Z"):
        response = client.post(
            f"/api/crm/leads/{lead['id']}/contacted",
            json={"note": "客户确认需求，约下周演示"},
            headers=ADMIN_HEADERS,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "contacting"
    assert parse_dt(body["first_contacted_at"]) == datetime(
        2026, 1, 6, 10, 30, tzinfo=timezone.utc
    )
    assert parse_dt(body["follow_up_due_at"]) == datetime(
        2026, 1, 9, 10, 30, tzinfo=timezone.utc
    )
    assert parse_dt(body["follow_up_due_at"]) - parse_dt(body["first_contacted_at"]) == timedelta(
        hours=72
    )


def test_repeated_contacted_only_extends_due_and_keeps_first_contact(client) -> None:
    with freeze_time(T0):
        lead = create_lead(client)
        client.post(
            f"/api/crm/leads/{lead['id']}/assign",
            json={"owner_user_id": str(OWNER_ID)},
            headers=ADMIN_HEADERS,
        )
    with freeze_time("2026-01-06T10:30:00Z"):
        first = client.post(
            f"/api/crm/leads/{lead['id']}/contacted",
            json={"note": "首次电话"},
            headers=ADMIN_HEADERS,
        ).json()

    with freeze_time("2026-01-07T10:30:00Z"):
        second = client.post(
            f"/api/crm/leads/{lead['id']}/contacted",
            json={"note": "二次回访"},
            headers=ADMIN_HEADERS,
        )
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["status"] == "contacting"
    assert parse_dt(body["first_contacted_at"]) == parse_dt(first["first_contacted_at"])
    assert parse_dt(body["follow_up_due_at"]) == datetime(
        2026, 1, 10, 10, 30, tzinfo=timezone.utc
    )


def test_follow_up_hours_follow_env(client, monkeypatch) -> None:
    monkeypatch.setattr(settings, "crm_lead_followup_hours", 8)
    monkeypatch.setattr(settings, "crm_lead_next_followup_hours", 96)
    with freeze_time(T0):
        lead = create_lead(client)
        assigned = client.post(
            f"/api/crm/leads/{lead['id']}/assign",
            json={"owner_user_id": str(OWNER_ID)},
            headers=ADMIN_HEADERS,
        ).json()
        assert parse_dt(assigned["follow_up_due_at"]) == datetime(
            2026, 1, 5, 17, 0, tzinfo=timezone.utc
        )
        contacted = client.post(
            f"/api/crm/leads/{lead['id']}/contacted",
            json={"note": "按 96 小时顺延"},
            headers=ADMIN_HEADERS,
        ).json()
    assert parse_dt(contacted["follow_up_due_at"]) == datetime(
        2026, 1, 9, 9, 0, tzinfo=timezone.utc
    )


def test_reassign_resets_follow_up_due(client) -> None:
    lead_id = make_lead(LeadStatus.CONTACTING)
    with freeze_time("2026-01-08T09:00:00Z"):
        response = client.post(
            f"/api/crm/leads/{lead_id}/reassign",
            json={"owner_user_id": "a0000000-0000-4000-8000-000000000004", "reason": "主管指派"},
            headers=ADMIN_HEADERS,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "contacting"
    assert parse_dt(body["follow_up_due_at"]) == datetime(
        2026, 1, 9, 9, 0, tzinfo=timezone.utc
    )
    assert body["owner_user_id"] == "a0000000-0000-4000-8000-000000000004"


def test_recycle_clears_owner_and_due(client) -> None:
    lead_id = make_lead(LeadStatus.CONTACTING)
    with freeze_time("2026-01-08T09:00:00Z"):
        response = client.post(f"/api/crm/leads/{lead_id}/recycle", headers=ADMIN_HEADERS)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "recycled"
    assert body["owner_user_id"] is None
    assert body["follow_up_due_at"] is None
    assert body["assigned_at"] is not None  # 历史字段保留，只清空归属与时限

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT owner_user_id, follow_up_due_at, status FROM crm_lead WHERE id = :lead_id"
            ),
            {"lead_id": lead_id},
        ).one()
    assert row.owner_user_id is None
    assert row.follow_up_due_at is None
    assert row.status == "recycled"


def test_recycle_from_recycled_is_illegal(client) -> None:
    lead_id = make_lead(LeadStatus.RECYCLED)
    response = client.post(f"/api/crm/leads/{lead_id}/recycle", headers=ADMIN_HEADERS)
    assert response.status_code == 409
    assert response.json()["details"]["allowed_actions"] == ["assign"]
