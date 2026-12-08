"""端到端主流程与 converted 保护。"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import engine
from tests.support import (
    ADMIN_HEADERS,
    OTHER_HEADERS,
    OWNER_ID,
    call_action,
    create_lead,
    make_lead,
)
from crm.state.lead import LeadStatus

LEAD_URL = "/api/crm/leads"


def test_full_lifecycle(client) -> None:
    lead = create_lead(client, company_name="  示例科技（北京）有限公司  ", mobile="+86 138 0000 0001")
    assert lead["company_name"] == "示例科技(北京)有限公司"
    assert lead["company_name_raw"] == "  示例科技（北京）有限公司  "
    assert lead["mobile"] == "13800000001"
    assert lead["status"] == "new"
    assert lead["allowed_actions"] == ["assign", "disqualify"]

    assigned = client.post(
        f"{LEAD_URL}/{lead['id']}/assign",
        json={"owner_user_id": str(OWNER_ID)},
        headers=ADMIN_HEADERS,
    ).json()
    assert assigned["status"] == "assigned"
    assert assigned["owner_user_id"] == str(OWNER_ID)
    assert assigned["allowed_actions"] == ["reassign", "contacted", "disqualify", "recycle"]

    contacted = client.post(
        f"{LEAD_URL}/{lead['id']}/contacted",
        json={"note": "已电话沟通，约演示"},
        headers=ADMIN_HEADERS,
    ).json()
    assert contacted["status"] == "contacting"

    qualified = client.post(f"{LEAD_URL}/{lead['id']}/qualify", headers=ADMIN_HEADERS).json()
    assert qualified["status"] == "qualified"
    assert qualified["qualified_at"] is not None
    assert qualified["allowed_actions"] == ["disqualify", "recycle"]

    recycled = client.post(f"{LEAD_URL}/{lead['id']}/recycle", headers=ADMIN_HEADERS).json()
    assert recycled["status"] == "recycled"
    assert recycled["owner_user_id"] is None
    assert recycled["follow_up_due_at"] is None
    assert recycled["allowed_actions"] == ["assign"]

    reassigned = client.post(
        f"{LEAD_URL}/{lead['id']}/assign",
        json={"owner_user_id": str(OWNER_ID)},
        headers=ADMIN_HEADERS,
    ).json()
    assert reassigned["status"] == "assigned"

    disqualified = client.post(
        f"{LEAD_URL}/{lead['id']}/disqualify",
        json={"reason": "competitor"},
        headers=ADMIN_HEADERS,
    ).json()
    assert disqualified["status"] == "disqualified"
    assert disqualified["disqualified_reason"] == "competitor"
    assert disqualified["allowed_actions"] == []

    detail = client.get(f"{LEAD_URL}/{lead['id']}", headers=ADMIN_HEADERS).json()
    assert [item["action"] for item in detail["follow_ups"]] == [
        "assign",
        "contacted",
        "qualify",
        "recycle",
        "assign",
        "disqualify",
    ]


def test_converted_lead_rejects_every_action(client) -> None:
    from crm.state.lead import LeadAction

    lead_id = make_lead(LeadStatus.CONVERTED)
    for action in LeadAction:
        response = call_action(client, lead_id, action)
        assert response.status_code == 409, f"{action.value}: {response.text}"
        assert response.json()["details"]["allowed_actions"] == []


def test_no_endpoint_writes_converted(client) -> None:
    disqualified_id = make_lead(LeadStatus.QUALIFIED)
    response = client.post(
        f"{LEAD_URL}/{disqualified_id}/disqualify",
        json={"reason": "no_fit"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "disqualified"

    recycled_id = make_lead(LeadStatus.QUALIFIED)
    response = client.post(f"{LEAD_URL}/{recycled_id}/recycle", headers=ADMIN_HEADERS)
    assert response.status_code == 200
    assert response.json()["status"] == "recycled"

    with engine.connect() as connection:
        count = connection.execute(
            text("SELECT COUNT(*) FROM crm_lead WHERE status = 'converted'")
        ).scalar_one()
        assert count == 0  # 接口没有任何路径写入 converted


def test_database_check_constraints_guard_status_and_score(client) -> None:
    lead = create_lead(client)
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE crm_lead SET status = 'archived' WHERE id = :lead_id"),
                {"lead_id": lead["id"]},
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE crm_lead SET initial_score = 101 WHERE id = :lead_id"),
                {"lead_id": lead["id"]},
            )
