#!/usr/bin/env python
"""离线自检：不需要数据库、Redis 或任何网络服务。

只导入标准库与纯业务模块（crm.state.lead、app.services.normalize、app.errors），
不读取 DATABASE_URL / REDIS_URL，可在没有 PG / Redis 的干净环境直接运行：

    python scripts/offline_selfcheck.py

全部通过退出码 0；任何一条断言失败退出码 1。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.errors import CrmError
from app.services.normalize import normalize_company_name, normalize_mobile
from crm.state.lead import (
    LEGAL_TRANSITIONS,
    IllegalTransition,
    LeadAction,
    LeadStatus,
    allowed_actions,
    illegal_pairs,
    legal_pairs,
    resolve,
)

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def expect_crm_error(code: str, status: int, fn, *args) -> tuple[bool, str]:
    try:
        fn(*args)
    except CrmError as exc:
        return (exc.code == code and exc.status_code == status), f"{exc.code}/{exc.status_code}"
    return False, "no raise"


def main() -> int:
    legal = legal_pairs()
    illegal = illegal_pairs()
    check("合法流转组合数 = 14", len(legal) == 14, str(len(legal)))
    check("非法流转组合数 = 28", len(illegal) == 28, str(len(illegal)))
    check(
        "7 状态 x 6 动作 = 42 全组合",
        len(legal) + len(illegal) == 42,
        f"{len(legal)}+{len(illegal)}",
    )
    check(
        "converted 无任何入边（本单接口不可达）",
        all(target is not LeadStatus.CONVERTED for row in LEGAL_TRANSITIONS.values() for target in row.values()),
    )
    check(
        "disqualified 与 converted 是终态（无出边）",
        not LEGAL_TRANSITIONS[LeadStatus.DISQUALIFIED] and not LEGAL_TRANSITIONS[LeadStatus.CONVERTED],
    )

    bad_resolve = [
        (status.value, action.value)
        for status, action in legal
        if resolve(status, action) is not LEGAL_TRANSITIONS[status][action]
    ]
    check("14 条合法流转 resolve 全部落到表里的目标状态", not bad_resolve, str(bad_resolve[:3]))

    leaks = [
        (status.value, action.value)
        for status, action in illegal
        if action in LEGAL_TRANSITIONS[status]
    ]
    check("28 条非法组合与流转表无交集", not leaks, str(leaks[:3]))

    sweep_ok = True
    sweep_detail = ""
    for status, action in illegal:
        try:
            resolve(status, action)
            sweep_ok = False
            sweep_detail = f"{status.value}/{action.value} 未抛异常"
            break
        except IllegalTransition as exc:
            if exc.allowed_actions != allowed_actions(status) or exc.current_status is not status:
                sweep_ok = False
                sweep_detail = f"{status.value}/{action.value} allowed_actions 不一致"
                break
    check("28 条非法组合全部抛 IllegalTransition 且 allowed_actions 与表一致", sweep_ok, sweep_detail)

    for status, action in (
        (LeadStatus.ASSIGNED, LeadAction.QUALIFY),
        (LeadStatus.DISQUALIFIED, LeadAction.ASSIGN),
    ):
        try:
            resolve(status, action)
            ok, detail = False, "未抛异常"
        except IllegalTransition as exc:
            ok = exc.current_status is status and exc.action is action
            detail = "allowed_actions=" + ",".join(a.value for a in exc.allowed_actions)
        check(f"非法流转 {status.value}->{action.value} 抛 IllegalTransition", ok, detail)

    mobile_cases = [
        ("+86 138-0013-8000", "13800138000"),
        ("138 0013 8000", "13800138000"),
        ("0086-138-0013-8000", "13800138000"),
        ("(138)0013-8000", "13800138000"),
        ("\uff11\uff13\uff18\uff10\uff10\uff11\uff13\uff18\uff10\uff10\uff10", "13800138000"),
        ("138\u200b0013\u200b8000", "13800138000"),
    ]
    for raw, expected in mobile_cases:
        got = normalize_mobile(raw)
        check(f"手机号规范化 {raw!r} -> {expected}", got == expected, str(got))

    ok, detail = expect_crm_error("CRM_LEAD_MOBILE_INVALID", 422, normalize_mobile, "+1 415 555 010")
    check("非法手机号 +1 415 555 010 -> 422 CRM_LEAD_MOBILE_INVALID", ok, detail)
    ok, detail = expect_crm_error("CRM_LEAD_MOBILE_INVALID", 422, normalize_mobile, "12345678901")
    check("非法手机号 12345678901 -> 422 CRM_LEAD_MOBILE_INVALID", ok, detail)
    check("空手机号返回 None（非必填来源允许为空）", normalize_mobile("   ") is None)

    company_cases = [
        ("\u3000示例科技\uff08北京\uff09有限公司\u3000", "示例科技(北京)有限公司"),
        ("示例科技\t有限公司\u3002", "示例科技有限公司"),
        ("  示例科技\u200b有限公司  ", "示例科技有限公司"),
        ("\uff25\uff38\uff21\uff2d\uff30\uff2c\uff25 科技", "EXAMPLE科技"),
    ]
    for raw, expected in company_cases:
        got = normalize_company_name(raw)
        check(f"企业名规范化 {raw!r} -> {expected}", got == expected, str(got))

    ok, detail = expect_crm_error("CRM_LEAD_COMPANY_NAME_INVALID", 422, normalize_company_name, "\u3000\u3000")
    check("空白企业名 -> 422 CRM_LEAD_COMPANY_NAME_INVALID", ok, detail)

    heavy = [m for m in ("fastapi", "sqlalchemy", "redis", "psycopg", "psycopg2") if m in sys.modules]
    check("未加载 fastapi/sqlalchemy/redis/psycopg（纯模块自检）", not heavy, ",".join(heavy))

    failed = [name for name, ok, _ in RESULTS if not ok]
    total = len(RESULTS)
    if failed:
        print(f"\nOFFLINE SELFCHECK: FAIL ({len(failed)}/{total} checks)")
        for name in failed:
            print(f"  - {name}")
        return 1
    print(f"\nOFFLINE SELFCHECK: PASS ({total}/{total} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
