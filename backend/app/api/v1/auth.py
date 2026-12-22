"""认证接口"""
import json
import re
import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import verify_password, create_access_token, hash_password
from app.models.audit_log import AuditLog
from app.models.sys_user import SysUser
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    TokenResponse,
)
from app.schemas.common import success

router = APIRouter(prefix="/auth", tags=["认证"])

_LETTER_RE = re.compile(r"[A-Za-z]")
_DIGIT_RE = re.compile(r"\d")


def _check_new_password_strength(new_password: str) -> None:
    """强度校验（全部 400，文案固定，见 ARCH §3.12）。"""
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="新密码长度至少 8 位")
    if len(new_password) > 64:
        raise HTTPException(status_code=400, detail="新密码长度不能超过 64 位")
    if not _LETTER_RE.search(new_password) or not _DIGIT_RE.search(new_password):
        raise HTTPException(status_code=400, detail="新密码需同时包含字母与数字")


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(SysUser).filter(SysUser.username == req.username).first()
    if not user or not verify_password(req.password, user.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    token = create_access_token({"sub": str(user.user_id), "username": user.username})
    return success(data=TokenResponse(
        access_token=token,
        user_id=user.user_id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
    ).model_dump())


@router.get("/users")
def list_users(db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """可选成员列表（用于项目成员管理下拉）。仅返回展示所需字段，不含密码哈希。"""
    users = db.query(SysUser).order_by(SysUser.user_id).all()
    return success(data=[{
        "user_id": u.user_id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role,
    } for u in users])


@router.post("/change-password")
def change_password(
    req: ChangePasswordRequest,
    user: SysUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """登录用户修改自己的密码（仅自己；bcrypt 重哈希 + 审计，不记录任何口令）。"""
    if not verify_password(req.old_password, user.password):
        raise HTTPException(status_code=400, detail="原密码不正确")
    _check_new_password_strength(req.new_password)
    if req.new_password == req.old_password:
        raise HTTPException(status_code=400, detail="新密码不能与原密码相同")
    user.password = hash_password(req.new_password)
    db.add(AuditLog(
        operator_id=user.user_id,
        entity_type="user",
        entity_id=user.user_id,
        action="change_password",
        detail="用户自助修改密码（bcrypt 重哈希，未记录口令）",
    ))
    db.commit()
    return success(data={"user_id": user.user_id, "username": user.username, "changed": True})


@router.post("/users/{user_id}/reset-password")
def reset_password(
    user_id: int,
    req: ResetPasswordRequest,
    user: SysUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """管理员重置他人密码（仅 admin；审计 detail 仅目标用户名）。"""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="权限不足：仅系统管理员可重置他人密码")
    target = db.query(SysUser).filter(SysUser.user_id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="目标用户不存在")
    _check_new_password_strength(req.new_password)
    target.password = hash_password(req.new_password)
    detail = json.dumps({"target_username": target.username, "by": user.username}, ensure_ascii=False)
    db.add(AuditLog(
        operator_id=user.user_id,
        entity_type="user",
        entity_id=target.user_id,
        action="reset_password",
        detail=detail[:500],
    ))
    db.commit()
    return success(data={"user_id": target.user_id, "username": target.username, "reset": True})
