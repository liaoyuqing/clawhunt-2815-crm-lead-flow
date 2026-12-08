"""跟进记录：每个动作一条，note/reason 落库，详情接口可回读。"""

from __future__ import annotations

from sqlalchemy import text

from app.db import engine
from tests.support import ADMIN_HEADERS, OWNER_ID, call_action, create_lead, make_lead
from crm.state.lead import LeadAction, LeadStatus

LEAD_URL = "/api/crm/leads"


def test_follow_up_row_written_for_every_action(client) -> None:
    lead = create_lead(client)
    head = {"X-Actor-Id": str(OWNER_ID), "X-Actor-Permissions": "crm.lead.assign"}

    client.post(
        f"{LEAD_URL}/{lead['id']}/assign",
        json={"owner_user_id": str(OWNER_ID)},
        headers=head,
    )
    client.post(
        f"{LEAD_URL}/{lead['id']}/contacted",
        json={"note": "客户说预算在二季度"},
        headers=head,
    )
    client.post(f"{LEAD_URL}/{lead['id']}/qualify", headers=head)

    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT action, from_status, to_status, note FROM crm_lead_follow_up"
                " WHERE lead_id = :lead_id ORDER BY created_at, id"
            ),
            {"lead_id": lead["id"]},
        ).all()
    assert [row.action for row in rows] == ["assign", "contacted", "qualify"]
    assert [row.to_status for row in rows] == ["assigned", "contacting", "qualified"]
    assert rows[1].note == "客户说预算在二季度"


def test_detail_exposes_history_and_allowed_actions(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    call_action(client, lead_id, LeadAction.CONTACTED)
    body = client.get(f"{LEAD_URL}/{lead_id}", headers=ADMIN_HEADERS).json()
    assert body["status"] == "contacting"
    assert len(body["follow_ups"]) == 1
    item = body["follow_ups"][0]
    assert item["action"] == "contacted"
    assert item["from_status"] == "assigned"
    assert item["to_status"] == "contacting"
    assert item["actor_user_id"] == "a0000000-0000-4000-8000-000000000001"


def test_reassign_reason_is_recorded(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    client.post(
        f"{LEAD_URL}/{lead_id}/reassign",
        json={"owner_user_id": "a0000000-0000-4000-8000-000000000004", "reason": "原负责人休假"},
        headers=ADMIN_HEADERS,
    )
    body = client.get(f"{LEAD_URL}/{lead_id}", headers=ADMIN_HEADERS).json()
    note = body["follow_ups"][0]["note"]
    assert "原负责人休假" in note


def test_reassign_requires_reason(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"{LEAD_URL}/{lead_id}/reassign",
        json={"owner_user_id": "a0000000-0000-4000-8000-000000000004"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422


def test_disqualify_reason_must_be_in_enum(client) -> None:
    lead_id = make_lead(LeadStatus.CONTACTING)
    response = client.post(
        f"{LEAD_URL}/{lead_id}/disqualify",
        json={"reason": "太贵了"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "CRM_LEAD_DISQUALIFY_REASON_INVALID"
    assert "no_budget" in body["details"]["allowed_reasons"]
