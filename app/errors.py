"""统一错误对象与错误码。

响应体固定为 {"code": ..., "message": ..., "details": {...}}，
非法流转的 code 必须是 CRM_LEAD_INVALID_TRANSITION（订单原文要求）。
"""

from __future__ import annotations

from typing import Any


class CrmError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_body(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}
