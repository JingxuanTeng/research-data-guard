"""统一错误响应。

约定：所有非 2xx 响应体结构一致（与成功体 `{code, message, data}` 同构，仅多一个兼容字段）：

    {"code": <HTTP 状态码>, "message": "<可直接展示的中文说明>", "data": <结构化明细|null>, "detail": "<同 message>"}

- `code`：0 表示成功；失败时取 HTTP 状态码（401/403/404/409/422/500），便于前端按业务码分支。
- `message`：人类可读、可直接弹窗展示；422 时为「参数校验失败：字段 原因」拼接。
- `data`：附加结构化数据，422 时为 `{"errors": [...]}`（保留 Pydantic 原始错误列表），其余为 None。
- `detail`：兼容字段，恒等于 `message`。历史前端（`e.response.data.detail`）与既有测试依赖它，
  保持字符串形态，避免旧调用方拿到 `[object Object]`。

注册在 `app.main`：HTTPException（含路由 404）、RequestValidationError、未捕获异常。
"""
import logging
from typing import Any

from fastapi import Request
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("rdg.errors")

# Starlette 内置的英文 detail → 中文提示，避免前端直接展示 "Not Found"
_FRIENDLY = {
    "Not Found": "接口或资源不存在",
    "Method Not Allowed": "请求方法不被允许",
    "Not authenticated": "未认证：缺少或无效的访问令牌",
}


def error_body(code: int, message: str, data: Any = None) -> dict:
    """构造统一错误体；`detail` 为向后兼容别名。"""
    return {"code": code, "message": message, "data": data, "detail": message}


def _field_path(err: dict) -> str:
    loc = [str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path", "header")]
    return ".".join(loc) or "请求参数"


def _validation_message(errors: list[dict]) -> str:
    parts = []
    for err in errors:
        msg = str(err.get("msg") or "取值非法")
        # Pydantic v2 自定义校验器会把异常文本包一层 "Value error, "
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        parts.append(f"{_field_path(err)} {msg}")
    return "参数校验失败：" + "；".join(parts)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    data: Any = None
    if isinstance(detail, str):
        message = _FRIENDLY.get(detail, detail)
    elif detail is None:
        message = "请求失败"
    else:
        # 少数场景 detail 为 dict/list（如自定义业务明细），整体放入 data 并给出概括性 message
        message = "请求失败"
        data = {"detail": jsonable_encoder(detail)}
    headers = getattr(exc, "headers", None)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.status_code, message, data),
        headers=headers,
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = jsonable_encoder(exc.errors())
    return JSONResponse(
        status_code=422,
        content=error_body(422, _validation_message(errors), {"errors": errors}),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未捕获异常: %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content=error_body(500, "服务器内部错误，请稍后重试"))


async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("数据库操作失败: %s %s", request.method, request.url.path)
    if isinstance(exc, OperationalError) or request.url.path == "/api/health":
        return JSONResponse(status_code=503, content=error_body(
            503, "数据库暂不可用，请检查数据库服务和后端连接配置"))
    return JSONResponse(status_code=500, content=error_body(500, "数据操作失败，请稍后重试"))
