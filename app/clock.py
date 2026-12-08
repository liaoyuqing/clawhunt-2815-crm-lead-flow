"""时间源：业务代码只从这里取“现在”，便于冻结时间测试。"""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """返回带 UTC 时区的当前时间。"""

    return datetime.now(timezone.utc)
