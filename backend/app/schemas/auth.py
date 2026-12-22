"""认证相关 DTO"""
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    display_name: str
    role: str


class ChangePasswordRequest(BaseModel):
    """登录用户修改自己的密码（仅改自己）。"""

    old_password: str
    new_password: str


class ResetPasswordRequest(BaseModel):
    """管理员重置他人密码。"""

    new_password: str
