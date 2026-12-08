"""AC4 与权限矩阵：assign/reassign 认权限，contacted/qualify 认负责人或权限。"""

from __future__ import annotations

from app.config import settings
from tests.support import (
    ADMIN_HEADERS,
    OTHER_HEADERS,
    OWNER_HEADERS,
    OWNER_ID,
    call_action,
    make_lead,
)
from crm.state.lead import LeadAction, LeadStatus


def test_contacted_rejected_for_non_owner_without_permission(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "越权尝试"},
        headers=OTHER_HEADERS,
    )
    assert response.status_code == 403, response.text
    body = response.json()
    assert body["code"] == "CRM_LEAD_PERMISSION_DENIED"
    assert body["details"]["action"] == "contacted"
    assert body["details"]["required"] == "lead_owner or crm.lead.assign"
    assert body["details"]["owner_user_id"] == str(OWNER_ID)


def test_contacted_allowed_for_current_owner(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "负责人本人跟进"},
        headers=OWNER_HEADERS,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "contacting"


def test_contacted_allowed_for_assign_permission_holder(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED, owner_id=None)
    response = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "主管代跟进"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 200, response.text


def test_qualify_rejected_for_non_owner_without_permission(client) -> None:
    lead_id = make_lead(LeadStatus.CONTACTING)
    response = call_action(client, lead_id, LeadAction.QUALIFY, headers=OTHER_HEADERS)
    assert response.status_code == 403
    assert response.json()["code"] == "CRM_LEAD_PERMISSION_DENIED"


def test_assign_requires_permission(client) -> None:
    lead_id = make_lead(LeadStatus.NEW)
    response = client.post(
        f"/api/crm/leads/{lead_id}/assign",
        json={"owner_user_id": str(OWNER_ID)},
        headers=OTHER_HEADERS,
    )
    assert response.status_code == 403
    assert response.json()["details"]["required_permission"] == "crm.lead.assign"


def test_reassign_requires_permission(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"/api/crm/leads/{lead_id}/reassign",
        json={"owner_user_id": "a0000000-0000-4000-8000-000000000004", "reason": "换人"},
        headers=OWNER_HEADERS,
    )
    assert response.status_code == 403
    assert response.json()["code"] == "CRM_LEAD_PERMISSION_DENIED"


def test_missing_actor_header_is_401(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(f"/api/crm/leads/{lead_id}/contacted", json={"note": "无身份"})
    assert response.status_code == 401
    assert response.json()["code"] == "CRM_LEAD_UNAUTHENTICATED"


def test_invalid_actor_uuid_is_401(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "坏身份"},
        headers={"X-Actor-Id": "not-a-uuid"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "CRM_LEAD_UNAUTHENTICATED"


def test_org_scope_mismatch_hides_lead(client) -> None:
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "跨租户"},
        headers={**ADMIN_HEADERS, "X-Org-Id": "ffffffff-ffff-4fff-8fff-ffffffffffff"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "CRM_LEAD_NOT_FOUND"


def test_disqualify_and_recycle_have_no_extra_permission_gate(client) -> None:
    """需求原文只对 assign/reassign 与 contacted/qualify 设了权限；这两条固定该口径。"""

    disqualified = make_lead(LeadStatus.NEW)
    response = client.post(
        f"/api/crm/leads/{disqualified}/disqualify",
        json={"reason": "no_fit"},
        headers=OTHER_HEADERS,
    )
    assert response.status_code == 200, response.text

    recycled = make_lead(LeadStatus.ASSIGNED)
    response = client.post(f"/api/crm/leads/{recycled}/recycle", headers=OTHER_HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["owner_user_id"] is None

def test_iam_stub_disabled_rejects_even_valid_identity_headers(client, monkeypatch) -> None:
    """fail-closed：CRM_LEAD_IAM_STUB=0 时不再信任任何请求头，带合法头也 401。"""

    monkeypatch.setattr(settings, "crm_lead_iam_stub", False)
    lead_id = make_lead(LeadStatus.ASSIGNED)
    response = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "伪造身份尝试"},
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 401, response.text
    body = response.json()
    assert body["code"] == "CRM_LEAD_IAM_NOT_CONFIGURED"
    assert body["details"] == {"crm_lead_iam_stub": False}
    assert "message" in body


def test_iam_stub_enabled_keeps_permission_matrix(client, monkeypatch) -> None:
    """CRM_LEAD_IAM_STUB=1（默认）时，原有 403/200 权限矩阵不变。"""

    monkeypatch.setattr(settings, "crm_lead_iam_stub", True)
    lead_id = make_lead(LeadStatus.ASSIGNED)

    denied = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "非负责人"},
        headers=OTHER_HEADERS,
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "CRM_LEAD_PERMISSION_DENIED"

    allowed = client.post(
        f"/api/crm/leads/{lead_id}/contacted",
        json={"note": "负责人本人"},
        headers=OWNER_HEADERS,
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "contacting"
