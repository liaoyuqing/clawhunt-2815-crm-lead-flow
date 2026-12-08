"""字段规范化：企业名、手机号、来源必填与初始评分的边界值。"""

from __future__ import annotations

import pytest

from app.errors import CrmError
from app.services.normalize import normalize_company_name, normalize_mobile
from tests.support import ADMIN_HEADERS, create_lead

LEAD_URL = "/api/crm/leads"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  示例科技（北京）有限公司  ", "示例科技(北京)有限公司"),
        ("示例科技　有限公司", "示例科技有限公司"),
        ("示例科技\t有限公司", "示例科技有限公司"),
        ("ａｂｃ科技 有限公司。", "abc科技有限公司"),
        ("示例科技\u200b有限公司", "示例科技有限公司"),
        ("示例科技，", "示例科技"),
    ],
)
def test_company_name_normalization(raw: str, expected: str) -> None:
    assert normalize_company_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "\u3000\u3000", "。"])
def test_company_name_blank_is_rejected(raw: str) -> None:
    with pytest.raises(CrmError) as excinfo:
        normalize_company_name(raw)
    assert excinfo.value.code == "CRM_LEAD_COMPANY_NAME_INVALID"
    assert excinfo.value.status_code == 422


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("13800000001", "13800000001"),
        ("138 0000 0001", "13800000001"),
        ("138-0000-0001", "13800000001"),
        ("+86 138-0000-0001", "13800000001"),
        ("0086 13800000001", "13800000001"),
        ("138\u200b0000\u200b0001", "13800000001"),
        ("138\u200d0000\u200c0001", "13800000001"),
        ("８６－１３８－００００－０００１", "13800000001"),
        (" 19900000002 ", "19900000002"),
        ("", None),
        (None, None),
    ],
)
def test_mobile_normalization(raw: str | None, expected: str | None) -> None:
    assert normalize_mobile(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["12345", "23800000001", "1380000000", "138000000011", "1380000000a", "+1 415 555 010"],
)
def test_mobile_invalid(raw: str) -> None:
    with pytest.raises(CrmError) as excinfo:
        normalize_mobile(raw)
    assert excinfo.value.code == "CRM_LEAD_MOBILE_INVALID"
    assert excinfo.value.status_code == 422


@pytest.mark.parametrize("source", ["website_form", "mini_program", "event"])
def test_mobile_required_sources(client, source: str) -> None:
    response = client.post(
        LEAD_URL,
        json={
            "org_id": "0b6a1f7e-1111-4a11-8a11-1a1a1a1a1a1a",
            "company_name": "示例科技",
            "mobile": "   ",
            "source": source,
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "CRM_LEAD_MOBILE_REQUIRED"
    assert body["details"]["source"] == source


def test_mobile_optional_for_referral(client) -> None:
    lead = create_lead(client, source="referral", mobile=None)
    assert lead["mobile"] is None
    assert lead["source"] == "referral"


@pytest.mark.parametrize("score", [0, 1, 59, 100])
def test_initial_score_accepts_integer_in_range(client, score: int) -> None:
    lead = create_lead(client, initial_score=score)
    assert lead["initial_score"] == score


@pytest.mark.parametrize("score", [-1, 101, 3.5, "80", True, None])
def test_initial_score_rejects_out_of_range_and_non_integer(client, score) -> None:
    response = client.post(
        LEAD_URL,
        json={
            "org_id": "0b6a1f7e-1111-4a11-8a11-1a1a1a1a1a1a",
            "company_name": "示例科技",
            "mobile": "13800000001",
            "source": "website_form",
            "initial_score": score,
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422, f"score={score!r} -> {response.text}"
    assert response.json()["code"] == "CRM_LEAD_VALIDATION_ERROR"


def test_unknown_source_is_rejected(client) -> None:
    response = client.post(
        LEAD_URL,
        json={
            "org_id": "0b6a1f7e-1111-4a11-8a11-1a1a1a1a1a1a",
            "company_name": "示例科技",
            "mobile": "13800000001",
            "source": "cold_call",
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "CRM_LEAD_VALIDATION_ERROR"


def test_invalid_mobile_via_api(client) -> None:
    response = client.post(
        LEAD_URL,
        json={
            "org_id": "0b6a1f7e-1111-4a11-8a11-1a1a1a1a1a1a",
            "company_name": "示例科技",
            "mobile": "12345",
            "source": "website_form",
        },
        headers=ADMIN_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "CRM_LEAD_MOBILE_INVALID"
