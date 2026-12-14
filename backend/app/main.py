"""FastAPI 应用入口"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.core.database import engine
from app.core.config import settings
from app.core.errors import (
    database_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.api.v1 import api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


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


@app.get("/api/health")
def health():
    # 校验登录和版本页所需表的读取权限，空表也可正常就绪。
    with engine.connect() as conn:
        conn.execute(text("SELECT user_id FROM sys_user LIMIT 1"))
        conn.execute(text("SELECT version_id FROM dataset_version LIMIT 1"))
    return {"code": 0, "message": "ok", "data": {"status": "healthy"}}


app.include_router(api_router, prefix="/api/v1")
