"""统一响应封装"""
from typing import Any, Optional
from pydantic import BaseModel

from app.core.errors import error_body


class ApiResponse(BaseModel):
    code: int = 0
    message: str = "ok"
    data: Optional[Any] = None


def success(data: Any = None, message: str = "ok") -> dict:
    return {"code": 0, "message": message, "data": data}


def error(message: str = "error", code: int = 500, data: Any = None) -> dict:
    """构造错误体；与异常处理器同一结构（含向后兼容的 `detail` 别名）。"""
    return error_body(code, message, data)

