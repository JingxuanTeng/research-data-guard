"""导入批次表 + 原始文件表 ORM"""
from sqlalchemy import BigInteger, String, Enum, DateTime, ForeignKey, Integer, SmallInteger, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class ImportBatch(Base):
    __tablename__ = "import_batch"
    batch_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset.dataset_id"), nullable=False)
    operator_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.user_id"), nullable=False)
    status: Mapped[str] = mapped_column(Enum("pending", "parsing", "checked", "failed", "imported"), default="pending")
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    error_msg: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    files: Mapped[list["ImportFile"]] = relationship(back_populates="batch")


class ImportFile(Base):
    __tablename__ = "import_file"
    file_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("import_batch.batch_id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    is_valid: Mapped[int] = mapped_column(SmallInteger, default=1)

    batch: Mapped["ImportBatch"] = relationship(back_populates="files")
