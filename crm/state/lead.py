"""线索状态机：本单所有状态流转的唯一权威表。

设计约束（对应订单【本单范围】）：
- 合法性只由 LEGAL_TRANSITIONS 决定，业务层不得自行 if/else 判断状态；
- converted 只能由线索转化接口写入，本表没有任何动作指向 converted；
- 非法流转抛 IllegalTransition，API 层统一转成 409 CRM_LEAD_INVALID_TRANSITION，
  details.allowed_actions 即当前状态允许的动作列表。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final, Mapping


class LeadStatus(StrEnum):
    """线索状态，取值与数据库 check 约束、接口返回一致。"""

    NEW = "new"
    ASSIGNED = "assigned"
    CONTACTING = "contacting"
    QUALIFIED = "qualified"
    DISQUALIFIED = "disqualified"
    RECYCLED = "recycled"
    CONVERTED = "converted"


class LeadAction(StrEnum):
    """本单开放的 6 个动作，与 6 个 POST 接口一一对应。"""

    ASSIGN = "assign"
    REASSIGN = "reassign"
    CONTACTED = "contacted"
    QUALIFY = "qualify"
    DISQUALIFY = "disqualify"
    RECYCLE = "recycle"


#: 状态 -> {动作: 目标状态}。同一状态内的动作顺序即 details.allowed_actions 的顺序。
LEGAL_TRANSITIONS: Final[Mapping[LeadStatus, Mapping[LeadAction, LeadStatus]]] = {
    LeadStatus.NEW: {
        LeadAction.ASSIGN: LeadStatus.ASSIGNED,
        LeadAction.DISQUALIFY: LeadStatus.DISQUALIFIED,
    },
    LeadStatus.ASSIGNED: {
        LeadAction.REASSIGN: LeadStatus.ASSIGNED,
        LeadAction.CONTACTED: LeadStatus.CONTACTING,
        LeadAction.DISQUALIFY: LeadStatus.DISQUALIFIED,
        LeadAction.RECYCLE: LeadStatus.RECYCLED,
    },
    LeadStatus.CONTACTING: {
        LeadAction.REASSIGN: LeadStatus.CONTACTING,
        LeadAction.CONTACTED: LeadStatus.CONTACTING,
        LeadAction.QUALIFY: LeadStatus.QUALIFIED,
        LeadAction.DISQUALIFY: LeadStatus.DISQUALIFIED,
        LeadAction.RECYCLE: LeadStatus.RECYCLED,
    },
    LeadStatus.QUALIFIED: {
        LeadAction.DISQUALIFY: LeadStatus.DISQUALIFIED,
        LeadAction.RECYCLE: LeadStatus.RECYCLED,
    },
    LeadStatus.DISQUALIFIED: {},
    LeadStatus.RECYCLED: {
        LeadAction.ASSIGN: LeadStatus.ASSIGNED,
    },
    LeadStatus.CONVERTED: {},
}

#: 终态：本单任何接口都不能进入，也不能从其中流转出去。
TERMINAL_STATUSES: Final[frozenset[LeadStatus]] = frozenset({LeadStatus.CONVERTED})


class IllegalTransition(Exception):
    """非法流转。携带当前状态与当前允许动作，供 API 组装 409 响应。"""

    def __init__(self, current_status: str | LeadStatus, action: str | LeadAction) -> None:
        try:
            self.current_status = LeadStatus(current_status)
        except ValueError:
            self.current_status = LeadStatus.NEW  # 未知状态按空流转表处理，必然非法
        try:
            self.action = LeadAction(action)
        except ValueError:
            self.action = LeadAction.ASSIGN
        self.allowed_actions = allowed_actions(self.current_status)
        super().__init__(
            f"线索当前状态 {self.current_status.value} 不允许执行 {self.action.value}"
        )


def allowed_actions(status: str | LeadStatus) -> tuple[LeadAction, ...]:
    """返回该状态下允许的动作（顺序稳定，便于比对与展示）。"""

    try:
        table = LEGAL_TRANSITIONS.get(LeadStatus(status))
    except ValueError:
        return ()
    if not table:
        return ()
    return tuple(table.keys())


def can_transition(status: str | LeadStatus, action: str | LeadAction) -> bool:
    """仅判断合法性，不抛异常。"""

    try:
        return LeadAction(action) in LEGAL_TRANSITIONS.get(LeadStatus(status), {})
    except ValueError:
        return False


def resolve(status: str | LeadStatus, action: str | LeadAction) -> LeadStatus:
    """返回目标状态；不合法时抛 IllegalTransition。"""

    try:
        table = LEGAL_TRANSITIONS[LeadStatus(status)]
    except (KeyError, ValueError) as exc:
        raise IllegalTransition(status, action) from exc
    try:
        return table[LeadAction(action)]
    except (KeyError, ValueError) as exc:
        raise IllegalTransition(status, action) from exc


def legal_pairs() -> tuple[tuple[LeadStatus, LeadAction], ...]:
    """全部合法 (状态, 动作) 组合，供参数化用例枚举。"""

    return tuple(
        (status, action)
        for status, table in LEGAL_TRANSITIONS.items()
        for action in table
    )


def illegal_pairs() -> tuple[tuple[LeadStatus, LeadAction], ...]:
    """全部非法 (状态, 动作) 组合，供参数化用例枚举。"""

    return tuple(
        (status, action)
        for status in LeadStatus
        for action in LeadAction
        if action not in LEGAL_TRANSITIONS.get(status, {})
    )
