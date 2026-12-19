"""数据版本表 ORM"""
from decimal import Decimal
from sqlalchemy import BigInteger, String, Enum, DateTime, ForeignKey, Integer, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class DatasetVersion(Base):
    __tablename__ = "dataset_version"
    version_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset.dataset_id"), nullable=False)
    version_no: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_version_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"))
    status: Mapped[str] = mapped_column(Enum("draft", "released", "archived"), default="draft")
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    issue_open_count: Mapped[int] = mapped_column(Integer, default=0)
    quality_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    published_at: Mapped[datetime.datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.user_id"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    samples: Mapped[list["SampleRecord"]] = relationship(back_populates="version")
    issues: Mapped[list["QualityIssue"]] = relationship(
        back_populates="version",
        primaryjoin="DatasetVersion.version_id == foreign(QualityIssue.version_id)",
    )
    experiments: Mapped[list["Experiment"]] = relationship(back_populates="version")
