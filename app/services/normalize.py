"""线索字段规范化。

规则（订单【本单范围】要求 company_name 与 mobile 都走独立规范化函数）：
- 企业名：NFKC 全角转半角 -> 去除零宽字符 -> 去除全部空白（含全角空格、制表符）
  -> 去掉末尾标点 -> 长度上限 200；规范化后为空即拒绝。
- 手机号：NFKC -> 去空白/零宽字符/连字符/点/括号 -> 去 +、0086、86 前缀 -> 必须匹配 1[3-9]\d{9}。
- 原始值另存 raw 字段，便于审计与回溯，接口展示的 company_name / mobile 是规范化值。
"""

from __future__ import annotations

import re
import unicodedata

from app.errors import CrmError

_MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")
_WHITESPACE_RE = re.compile(r"[\s\u3000\u00a0\u200b\ufeff]+")
_MOBILE_NOISE_RE = re.compile(r"[\s\u3000\u00a0\u200b\u200c\u200d\ufeff()（）\-－—–_.·]")
_TRAILING_PUNCT = "。．.，,、;；:："
_COMPANY_MAX_LEN = 200


def _nfkc(value: str) -> str:
    return unicodedata.normalize("NFKC", value)


def normalize_company_name(raw: str | None) -> str:
    """返回规范化企业名；无法得到有效名称时抛 422。"""

    if raw is None:
        raise CrmError(
            "CRM_LEAD_COMPANY_NAME_INVALID",
            "company_name 不能为空",
            status_code=422,
            details={"field": "company_name"},
        )
    text = _nfkc(raw)
    text = _WHITESPACE_RE.sub("", text)
    text = text.strip(_TRAILING_PUNCT)
    if not text:
        raise CrmError(
            "CRM_LEAD_COMPANY_NAME_INVALID",
            "company_name 规范化后为空",
            status_code=422,
            details={"field": "company_name", "normalized": ""},
        )
    if len(text) > _COMPANY_MAX_LEN:
        raise CrmError(
            "CRM_LEAD_COMPANY_NAME_INVALID",
            f"company_name 规范化后超过 {_COMPANY_MAX_LEN} 字符",
            status_code=422,
            details={"field": "company_name", "length": len(text)},
        )
    return text


def normalize_mobile(raw: str | None) -> str | None:
    """返回规范化手机号；空输入返回 None，格式不合法抛 422。"""

    if raw is None:
        return None
    text = _nfkc(str(raw)).strip()
    if not text:
        return None
    text = _MOBILE_NOISE_RE.sub("", text)
    text = text.lstrip("+")
    if text.startswith("0086"):
        text = text[4:]
    elif text.startswith("86") and len(text) == 13:
        text = text[2:]
    if not _MOBILE_RE.match(text):
        raise CrmError(
            "CRM_LEAD_MOBILE_INVALID",
            "mobile 不是合法的中国大陆手机号",
            status_code=422,
            details={"field": "mobile", "input": str(raw)},
        )
    return text
