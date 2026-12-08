"""状态机单元测试：14 条合法流转各一条用例、28 条非法流转逐条覆盖。"""

from __future__ import annotations

import pytest

from crm.state.lead import (
    LEGAL_TRANSITIONS,
    IllegalTransition,
    LeadAction,
    LeadStatus,
    allowed_actions,
    can_transition,
    illegal_pairs,
    legal_pairs,
    resolve,
)

LEGAL_CASES = legal_pairs()
ILLEGAL_CASES = illegal_pairs()
LEGAL_IDS = [f"{status.value}->{action.value}" for status, action in LEGAL_CASES]
ILLEGAL_IDS = [f"{status.value}+{action.value}" for status, action in ILLEGAL_CASES]


def test_table_shape() -> None:
    assert set(LEGAL_TRANSITIONS) == set(LeadStatus)
    assert len(LEGAL_CASES) == 14
    assert len(ILLEGAL_CASES) == 28
    assert len(LEGAL_CASES) + len(ILLEGAL_CASES) == len(LeadStatus) * len(LeadAction)


def test_converted_is_never_a_target() -> None:
    targets = {target for table in LEGAL_TRANSITIONS.values() for target in table.values()}
    assert LeadStatus.CONVERTED not in targets
    assert allowed_actions(LeadStatus.CONVERTED) == ()
    assert LEGAL_TRANSITIONS[LeadStatus.CONVERTED] == {}


@pytest.mark.parametrize(("current", "action"), LEGAL_CASES, ids=LEGAL_IDS)
def test_legal_transition(current: LeadStatus, action: LeadAction) -> None:
    target = resolve(current, action)
    assert target is LEGAL_TRANSITIONS[current][action]
    assert action in allowed_actions(current)
    assert can_transition(current, action) is True


@pytest.mark.parametrize(("current", "action"), ILLEGAL_CASES, ids=ILLEGAL_IDS)
def test_illegal_transition(current: LeadStatus, action: LeadAction) -> None:
    assert can_transition(current, action) is False
    with pytest.raises(IllegalTransition) as excinfo:
        resolve(current, action)
    error = excinfo.value
    assert error.current_status is current
    assert error.action is action
    assert error.allowed_actions == allowed_actions(current)


def test_string_inputs_are_coerced() -> None:
    assert resolve("new", "assign") is LeadStatus.ASSIGNED
    assert can_transition("recycled", "assign") is True


def test_unknown_values_are_illegal() -> None:
    with pytest.raises(IllegalTransition):
        resolve("archived", "assign")
    with pytest.raises(IllegalTransition):
        resolve("new", "convert")
