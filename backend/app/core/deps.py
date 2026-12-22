"""FastAPI 依赖注入：当前用户 / 管理员校验"""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.sys_user import SysUser

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> SysUser:
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的认证凭据")
    user = db.query(SysUser).filter(SysUser.user_id == int(payload["sub"])).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    return user


def require_admin(user: SysUser = Depends(get_current_user)) -> SysUser:
    """实验中心执行类端点统一管理员门禁（与 core/permissions.py 同口径：sys_user.role == 'admin'）。"""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="权限不足：该实验操作为系统管理员专属")
    return user
