"""真实 HTTP 冒烟：先启动 uvicorn，再设 SMOKE_BASE_URL 指向它。

覆盖：创建与规范化、assign(+24h)、contacted(+72h)、qualify、recycle 清空、
退回后再次分配、越权 403、非法流转 409、健康检查。全部通过退出码 0。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime

import httpx

BASE_URL = (os.environ.get("SMOKE_BASE_URL") or "").rstrip("/")
if not BASE_URL:
    print("SMOKE_BASE_URL 未设置：请指向已启动的 uvicorn 服务（http:// + 主机 + 端口）。")
    sys.exit(2)

ADMIN = {
    "X-Actor-Id": "a0000000-0000-4000-8000-000000000001",
    "X-Actor-Permissions": "crm.lead.assign",
}
OWNER_ID = "a0000000-0000-4000-8000-000000000002"
STRANGER = {"X-Actor-Id": "a0000000-0000-4000-8000-000000000003"}
ORG_ID = "0b6a1f7e-1111-4a11-8a11-1a1a1a1a1a1a"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main() -> int:
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
        health = client.get("/healthz")
        check("healthz", health.status_code == 200 and health.json()["database"] is True, health.text)

        created = client.post(
            "/api/crm/leads",
            json={
                "org_id": ORG_ID,
                "company_name": "  示例科技（北京）有限公司  ",
                "mobile": "+86 138-0000-0001",
                "source": "website_form",
                "initial_score": 66,
            },
            headers=ADMIN,
        )
        body = created.json()
        check("create 201", created.status_code == 201, f"HTTP {created.status_code}")
        check("company_name 规范化", body["company_name"] == "示例科技(北京)有限公司", body["company_name"])
        check("mobile 规范化", body["mobile"] == "13800000001", str(body["mobile"]))
        lead_id = body["id"]

        assigned = client.post(
            f"/api/crm/leads/{lead_id}/assign",
            json={"owner_user_id": OWNER_ID},
            headers=ADMIN,
        ).json()
        delta = parse_dt(assigned["follow_up_due_at"]) - parse_dt(assigned["assigned_at"])
        check("assign -> assigned", assigned["status"] == "assigned", assigned["status"])
        check("assign 时限 = +24h", delta.total_seconds() == 24 * 3600, f"{delta}")

        contacted = client.post(
            f"/api/crm/leads/{lead_id}/contacted",
            json={"note": "冒烟：首次电话沟通"},
            headers=ADMIN,
        ).json()
        delta = parse_dt(contacted["follow_up_due_at"]) - parse_dt(contacted["first_contacted_at"])
        check("contacted -> contacting", contacted["status"] == "contacting", contacted["status"])
        check("contacted 顺延 = +72h", delta.total_seconds() == 72 * 3600, f"{delta}")

        qualified = client.post(f"/api/crm/leads/{lead_id}/qualify", headers=ADMIN).json()
        check("qualify -> qualified", qualified["status"] == "qualified", qualified["status"])

        recycled = client.post(f"/api/crm/leads/{lead_id}/recycle", headers=ADMIN).json()
        check(
            "recycle 清空 owner 与时限",
            recycled["owner_user_id"] is None and recycled["follow_up_due_at"] is None,
            f"owner={recycled['owner_user_id']} due={recycled['follow_up_due_at']}",
        )

        again = client.post(
            f"/api/crm/leads/{lead_id}/assign",
            json={"owner_user_id": OWNER_ID},
            headers=ADMIN,
        )
        check("recycled 可再次分配", again.status_code == 200 and again.json()["status"] == "assigned",
              f"HTTP {again.status_code}")

        stranger = client.post(
            f"/api/crm/leads/{lead_id}/contacted",
            json={"note": "越权"},
            headers=STRANGER,
        )
        check("非负责人无权限 403", stranger.status_code == 403 and
              stranger.json()["code"] == "CRM_LEAD_PERMISSION_DENIED", f"HTTP {stranger.status_code}")

        illegal = client.post(f"/api/crm/leads/{lead_id}/qualify", headers=ADMIN)
        check(
            "非法流转 409 + allowed_actions",
            illegal.status_code == 409
            and illegal.json()["code"] == "CRM_LEAD_INVALID_TRANSITION",
            f"HTTP {illegal.status_code} {json.dumps(illegal.json()['details'], ensure_ascii=False)}",
        )

        detail = client.get(f"/api/crm/leads/{lead_id}", headers=ADMIN).json()
        check("详情含跟进记录", len(detail["follow_ups"]) >= 5, f"{len(detail['follow_ups'])} 条")

    failed = [item for item in results if not item[1]]
    print(f"SMOKE RESULT: {'PASS' if not failed else 'FAIL'} ({len(results) - len(failed)}/{len(results)} checks)")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
