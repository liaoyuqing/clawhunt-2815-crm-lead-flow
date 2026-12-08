"""线索字段词表：来源与不合格原因。"""

from __future__ import annotations

from enum import StrEnum


class LeadSource(StrEnum):
    """线索来源。前三种为线上/活动表单来源，必须带手机号。"""

    WEBSITE_FORM = "website_form"
    MINI_PROGRAM = "mini_program"
    EVENT = "event"
    REFERRAL = "referral"
    OTHER = "other"


#: 该来源集合下 mobile 必填；其余来源允许只留企业名。
MOBILE_REQUIRED_SOURCES: frozenset[LeadSource] = frozenset(
    {LeadSource.WEBSITE_FORM, LeadSource.MINI_PROGRAM, LeadSource.EVENT}
)


class DisqualifyReason(StrEnum):
    """不合格原因枚举，接口只接受这些取值。"""

    NO_BUDGET = "no_budget"
    NO_FIT = "no_fit"
    DUPLICATE = "duplicate"
    INVALID_CONTACT = "invalid_contact"
    COMPETITOR = "competitor"
    OUT_OF_SCOPE = "out_of_scope"
