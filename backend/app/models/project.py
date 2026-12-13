"""项目表 + 项目成员表 ORM"""
from sqlalchemy import BigInteger, String, DateTime, ForeignKey, Enum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class Project(Base):
    __tablename__ = "project"
    project_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.user_id"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    members: Mapped[list["ProjectMember"]] = relationship(back_populates="project")


class ProjectMember(Base):
    __tablename__ = "project_member"
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.user_id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Enum("owner", "editor", "reviewer", "viewer"), default="viewer")
    joined_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="members")
