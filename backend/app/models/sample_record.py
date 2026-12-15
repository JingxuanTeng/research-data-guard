"""样本记录表 + 变更历史表 ORM"""
from decimal import Decimal
from sqlalchemy import BigInteger, String, DateTime, ForeignKey, SmallInteger, Text, JSON, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class SampleRecord(Base):
    __tablename__ = "sample_record"
    sample_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id", ondelete="CASCADE"), nullable=False)
    sample_no: Mapped[str] = mapped_column(String(64), nullable=False)
    image_path: Mapped[str | None] = mapped_column(String(255))
    label: Mapped[str | None] = mapped_column(String(32))
    # 通用数值列（置信度/阈值），供 range 规则检测，业务含义由 dataset_schema 标注
    numeric_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    bbox_json: Mapped[dict | list | None] = mapped_column(JSON)
    is_valid: Mapped[int] = mapped_column(SmallInteger, default=1)

    version: Mapped["DatasetVersion"] = relationship(back_populates="samples")


class SampleRecordHist(Base):
    __tablename__ = "sample_record_hist"
    hist_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sample_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sample_record.sample_id"), nullable=False)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"), nullable=False)
    repair_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("repair_record.repair_id"))
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())
