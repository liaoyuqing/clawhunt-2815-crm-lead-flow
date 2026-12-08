"""写接口限流：真实 Redis 固定窗口，超限返回 429。"""

from __future__ import annotations

import pytest

from app.services.ratelimit import limiter
from tests.support import ADMIN_HEADERS, DEFAULT_LEAD


def test_write_endpoints_are_rate_limited(client, monkeypatch) -> None:
    if not limiter.ping():
        pytest.skip("Redis 不可用，限流用例需要真实 Redis")
    monkeypatch.setattr(limiter, "limit", 2)
    payload = {**DEFAULT_LEAD, "mobile": "13800000009"}

    for _ in range(2):
        response = client.post("/api/crm/leads", json=payload, headers=ADMIN_HEADERS)
        assert response.status_code == 201, response.text

    response = client.post("/api/crm/leads", json=payload, headers=ADMIN_HEADERS)
    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "CRM_LEAD_RATE_LIMITED"
    assert body["details"]["limit"] == 2


def test_healthz_reports_real_dependencies(client) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["database"] is True
    assert body["redis"] is True
