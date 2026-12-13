"""用户表 ORM"""
from sqlalchemy import BigInteger, String, Enum, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
import datetime


class SysUser(Base):
    __tablename__ = "sys_user"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(Enum("admin", "member"), default="member")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())
