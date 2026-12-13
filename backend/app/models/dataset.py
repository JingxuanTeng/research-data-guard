"""数据集表 + 字段字典表 ORM"""
from sqlalchemy import BigInteger, String, Enum, DateTime, ForeignKey, func, SmallInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class Dataset(Base):
    __tablename__ = "dataset"
    dataset_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    schemas: Mapped[list["DatasetSchema"]] = relationship(back_populates="dataset")


class DatasetSchema(Base):
    __tablename__ = "dataset_schema"
    schema_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset.dataset_id", ondelete="CASCADE"), nullable=False)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    field_type: Mapped[str] = mapped_column(Enum("string", "number", "json", "label"), default="string")
    required: Mapped[int] = mapped_column(SmallInteger, default=0)
    allowed_values: Mapped[str | None] = mapped_column(String(500))

    dataset: Mapped["Dataset"] = relationship(back_populates="schemas")
