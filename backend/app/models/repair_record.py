"""修复记录表 ORM"""
from sqlalchemy import BigInteger, String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
import datetime


class RepairRecord(Base):
    __tablename__ = "repair_record"
    repair_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    from_version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"), nullable=False)
    to_version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"), nullable=False)
    issue_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("quality_issue.issue_id"), nullable=False)
    operator_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.user_id"), nullable=False)
    repair_detail: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())
