"""认证接口"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import verify_password, create_access_token
from app.models.sys_user import SysUser
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.common import success

router = APIRouter(prefix="/auth", tags=["认证"])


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
