"""项目相关 DTO"""
from pydantic import BaseModel
import datetime


class ProjectCreate(BaseModel):
    name: str
    description: str | None = None


class ProjectOut(BaseModel):
    project_id: int
    name: str
    description: str | None
    owner_id: int
    created_at: datetime.datetime
    class Config:
        from_attributes = True


class MemberAdd(BaseModel):
    user_id: int
    role: str = "viewer"


class MemberRoleUpdate(BaseModel):
    role: str


class MemberOut(BaseModel):
    project_id: int
    user_id: int
    role: str
    joined_at: datetime.datetime
    class Config:
        from_attributes = True


class PermissionMatrixOut(BaseModel):
    """权限矩阵：roles × actions 的允许/拒绝矩阵。"""
    roles: list[str]
    actions: list[str]
    matrix: dict[str, dict[str, bool]]
