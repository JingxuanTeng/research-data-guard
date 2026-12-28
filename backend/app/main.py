"""FastAPI 应用入口"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.core.database import engine
from app.core.config import settings
from app.core.errors import (
    database_error_handler,
    error_body,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.lab_db import LabConfigMissing
from app.core import lab_cities, lab_service
from app.api.v1 import api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 实验中心定时备份调度（单实例假设；RDG_DISABLE_SCHEDULER=1 或配置关闭则不启动）
    lab_cities.initialize()
    stop_event = lab_service.start_scheduler()
    try:
        yield
    finally:
        lab_service.stop_scheduler(stop_event)


app = FastAPI(
    title="研数盾 API",
    description="科研数据治理平台 - 异常影响追踪",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 统一错误响应：HTTPException / 入参校验 / 未捕获异常 均返回 {code, message, data, detail}
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(SQLAlchemyError, database_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)


async def lab_config_missing_handler(request: Request, exc: LabConfigMissing) -> JSONResponse:
    """实验中心 DSN 缺失 → 503 + 中文原因（任何情况下都不返回 500）。"""
    return JSONResponse(status_code=503, content=error_body(503, str(exc)))


app.add_exception_handler(LabConfigMissing, lab_config_missing_handler)


@app.get("/api/health")
def health():
    # 校验登录和版本页所需表的读取权限，空表也可正常就绪。
    with engine.connect() as conn:
        conn.execute(text("SELECT user_id FROM sys_user LIMIT 1"))
        conn.execute(text("SELECT version_id FROM dataset_version LIMIT 1"))
    return {"code": 0, "message": "ok", "data": {"status": "healthy"}}


app.include_router(api_router, prefix="/api/v1")
