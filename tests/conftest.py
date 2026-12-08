"""pytest 夹具：真实 PostgreSQL 16 库 + 真实 Redis。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if not os.environ.get("DATABASE_URL"):
    raise RuntimeError(
        "未设置 DATABASE_URL：请指向专用的 PostgreSQL 16 测试库"
        "（形如 postgresql+psycopg://user:password@host:5432/db）。"
        "套件会在该库执行 alembic upgrade head，并按用例清空 crm_lead 两张表。"
    )
os.environ.setdefault("REDIS_URL", "redis://redis:6379/9")

from fastapi.testclient import TestClient  # noqa: E402
from redis import Redis  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402

REDIS_URL = os.environ["REDIS_URL"]


def _flush_redis() -> None:
    client = Redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1)
    try:
        client.flushdb()
    except Exception:  # pragma: no cover - Redis 不可用时放行，限流用例会显式跳过
        pass
    finally:
        client.close()


def _truncate() -> None:
    with engine.begin() as connection:
        connection.execute(
            text("TRUNCATE TABLE crm_lead_follow_up, crm_lead RESTART IDENTITY CASCADE")
        )


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """用 Alembic 真实迁移测试库，顺带验证迁移脚本可执行。"""

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(ROOT),
        env={**os.environ},
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "alembic upgrade head 失败：\n"
            f"stdout={result.stdout}\nstderr={result.stderr}"
        )


@pytest.fixture(autouse=True)
def clean_state(migrated_database) -> None:
    _truncate()
    _flush_redis()
    yield
    _truncate()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
