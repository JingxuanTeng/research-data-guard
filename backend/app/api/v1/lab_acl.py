"""数据库实验中心：自主存取控制实验接口（Tab f）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core import lab_service
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models.sys_user import SysUser
from app.schemas.common import success

router = APIRouter(prefix="/lab", tags=["实验中心-存取控制"])


@router.get("/acl/accounts")
def lab_acl_accounts(user: SysUser = Depends(get_current_user)):
    """6 个 rdg_* 账号（只回 has_password，绝不返回 authentication_string）。"""
    return success(data=lab_service.acl_accounts())


@router.get("/acl/grants")
def lab_acl_grants(
    user: str | None = Query(default=None, max_length=64),
    host: str | None = Query(default=None, max_length=64),
    current: SysUser = Depends(get_current_user),
):
    """账号授权清单（SHOW GRANTS）；不传 user 则列全部 rdg_* 账号。"""
    return success(data=lab_service.acl_grants(user, host))


@router.post("/acl/grant")
def lab_acl_grant(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    """GRANT SELECT ON research_data_guard.lab_acl_demo TO 'rdg_lab_demo'@'localhost'。"""
    return success(data=lab_service.acl_grant(db, user.user_id))


@router.post("/acl/revoke")
def lab_acl_revoke(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    """回收演示授权（不存在 → 409）。"""
    return success(data=lab_service.acl_revoke(db, user.user_id))


@router.post("/acl/test")
def lab_acl_test(user: SysUser = Depends(require_admin)):
    """用 rdg_lab_demo 连接探测授权状态（预期未授权 1142 / 授权后 2 行）。"""
    return success(data=lab_service.acl_test())


@router.get("/acl/ai-readonly-check")
def lab_acl_ai_readonly_check(user: SysUser = Depends(get_current_user)):
    """P1-4：rdg_ai_ro 读 sys_user → 1142 反证（AI 无法触达口令哈希）。"""
    return success(data=lab_service.acl_ai_readonly_check())
