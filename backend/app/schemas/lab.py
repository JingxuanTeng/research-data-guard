"""数据库实验中心请求/响应 DTO（结构/类型/范围校验；强度类校验在端点内返回 400）。"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# 业务错误统一 400（不用 422）的校验在端点内手写；本模块只做 Pydantic 层。
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ViewUpdateRequest(BaseModel):
    """更新视图演示行：UPDATE v_lab_dataset_basic SET description=? WHERE id=?"""

    id: int = Field(ge=1, le=1_000_000)
    description: str = Field(max_length=500)


class ViewResetRequest(BaseModel):
    """复原视图演示行；id 为空 = 复原全部种子行。"""

    id: int | None = Field(default=None, ge=1, le=1_000_000)


class ParentTrial(BaseModel, extra="forbid"):
    table: Literal["parent"]
    pid: int = Field(strict=True, ge=0, le=4294967295)
    name: str = Field(min_length=1, max_length=32)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        if not value.strip() or not value.isprintable():
            raise ValueError("请输入可显示的名称")
        return value


class ChildTrial(BaseModel, extra="forbid"):
    table: Literal["child"]
    cid: int = Field(strict=True, ge=0, le=4294967295)
    pid: int = Field(strict=True, ge=0, le=4294967295)


class IntegrityRunRequest(BaseModel):
    case_id: Literal["pk_dup", "uk_dup", "fk_missing", "biz_pk_dup", "biz_fk_missing"]


class RoutineRunRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    args: list[int] = Field(default_factory=list, max_length=4)


class TriggerDemoRequest(BaseModel):
    version_id: int = 1


class RestoreRequest(BaseModel):
    confirm: str = ""


class ScheduleUpdateRequest(BaseModel):
    enabled: bool
    interval_hours: int = Field(default=6, ge=1, le=24)
    keep_n: int = Field(default=7, ge=1, le=30)
    daily_time: str | None = None

    @field_validator("daily_time")
    @classmethod
    def _check_daily_time(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not TIME_RE.fullmatch(v):
            raise ValueError("daily_time 格式必须为 HH:MM（00:00~23:59）")
        return v


class ConcurrencyRequest(BaseModel):
    scenario: Literal[1, 2, 3]
