"""运行配置：一律从环境变量读取，不落代码、不落仓库。"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # 连接串由部署方提供，形如 postgresql+psycopg://user:password@host:5432/db
    database_url: str = "postgresql+psycopg://crm_app@db:5432/crm_lead"
    redis_url: str = "redis://redis:6379/0"
    redis_enabled: bool = True

    # 身份桩开关：默认开启，仅供本地/测试；生产在真实 IAM 就绪前必须置 "0"（fail-closed）
    crm_lead_iam_stub: bool = True

    # 跟进时限（小时），订单要求可用环境变量覆盖
    crm_lead_followup_hours: int = 24
    crm_lead_next_followup_hours: int = 72

    # 写接口限流（每分钟每身份每路由），0 表示关闭
    crm_lead_rate_limit_per_minute: int = 120

    sql_echo: bool = False
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
