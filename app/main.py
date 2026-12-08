"""FastAPI 应用入口。"""

from __future__ import annotations

import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.leads import router as leads_router
from app.config import settings
from app.errors import CrmError
from app.services.ratelimit import limiter

logging.basicConfig(level=settings.log_level)

app = FastAPI(
    title="CRM 线索服务（S2-CRM-021）",
    version="1.0.0",
    description="线索字段规范化、分配、跟进、退回公海的状态流转接口。",
)
app.include_router(leads_router, prefix="/api/crm")


@app.exception_handler(CrmError)
async def crm_error_handler(request: Request, exc: CrmError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_body())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = [
        {
            "loc": list(item.get("loc", ())),
            "msg": item.get("msg"),
            "type": item.get("type"),
        }
        for item in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "code": "CRM_LEAD_VALIDATION_ERROR",
            "message": "请求参数校验失败",
            "details": {"errors": errors},
        },
    )


@app.get("/healthz")
def healthz(session: Session = Depends(get_db)) -> JSONResponse:
    database_ok = True
    try:
        database_ok = session.execute(text("SELECT 1")).scalar() == 1
    except Exception:  # pragma: no cover - 仅在数据库不可用时触发
        database_ok = False
    redis_ok = limiter.ping()
    body = {"status": "ok" if database_ok else "degraded", "database": database_ok, "redis": redis_ok}
    return JSONResponse(status_code=200 if database_ok else 503, content=body)
