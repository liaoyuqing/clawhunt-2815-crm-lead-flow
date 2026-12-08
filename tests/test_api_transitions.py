"""接口层流转矩阵：同一张表驱动 14 条合法 + 28 条非法。"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db import engine
from crm.state.lead import (
    LEGAL_TRANSITIONS,
    LeadStatus,
    allowed_actions,
    illegal_pairs,
    legal_pairs,
)
from tests.support import call_action, make_lead

LEGAL_CASES = legal_pairs()
ILLEGAL_CASES = illegal_pairs()


def _db_status(lead_id) -> str:
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT status FROM crm_lead WHERE id = :lead_id"), {"lead_id": lead_id}
        ).scalar_one()


@pytest.mark.parametrize(
    ("current", "action"),
    LEGAL_CASES,
    ids=[f"{status.value}->{action.value}" for status, action in LEGAL_CASES],
)
def test_legal_action_via_http(client, current: LeadStatus, action) -> None:
    lead_id = make_lead(current)
    response = call_action(client, lead_id, action)
    assert response.status_code == 200, response.text
    payload = response.json()
    expected = LEGAL_TRANSITIONS[current][action]
    assert payload["status"] == expected.value
    assert _db_status(lead_id) == expected.value
    assert any(
        item["action"] == action.value and item["from_status"] == current.value
        for item in payload["follow_ups"]
    )
    assert payload["allowed_actions"] == [item.value for item in allowed_actions(expected)]


@pytest.mark.parametrize(
    ("current", "action"),
    ILLEGAL_CASES,
    ids=[f"{status.value}+{action.value}" for status, action in ILLEGAL_CASES],
)
def test_illegal_action_returns_409(client, current: LeadStatus, action) -> None:
    lead_id = make_lead(current)
    response = call_action(client, lead_id, action)
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["code"] == "CRM_LEAD_INVALID_TRANSITION"
    assert body["details"]["current_status"] == current.value
    assert body["details"]["action"] == action.value
    assert body["details"]["allowed_actions"] == [
        item.value for item in allowed_actions(current)
    ]
    assert _db_status(lead_id) == current.value
