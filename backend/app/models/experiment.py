"""实验表 + 实验指标表 + 实验多版本绑定 + 复现信息 ORM"""
from sqlalchemy import BigInteger, String, Enum, DateTime, ForeignKey, Integer, JSON, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class Experiment(Base):
    __tablename__ = "experiment"
    experiment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(Enum("running", "completed", "failed"), default="running")
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("sys_user.user_id"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    version: Mapped["DatasetVersion"] = relationship(back_populates="experiments")
    metrics: Mapped[list["ExperimentMetric"]] = relationship(back_populates="experiment", cascade="all, delete-orphan")


class ExperimentMetric(Base):
    __tablename__ = "experiment_metric"
    experiment_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("experiment.experiment_id", ondelete="CASCADE"), primary_key=True)
    metric_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    split: Mapped[str] = mapped_column(Enum("train", "val", "test"), primary_key=True)
    metric_value: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)

    experiment: Mapped["Experiment"] = relationship(back_populates="metrics")


class ExperimentVersion(Base):
    """实验↔版本 多对多（标注用途），v_lineage_edge 的 used_by 边读取本表。"""
    __tablename__ = "experiment_version"
    experiment_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("experiment.experiment_id", ondelete="CASCADE"), primary_key=True)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"), primary_key=True)
    purpose: Mapped[str] = mapped_column(Enum("train", "val", "test", "baseline"), default="train")


class ExperimentConfig(Base):
    """实验复现信息（1:1）。"""
    __tablename__ = "experiment_config"
    experiment_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("experiment.experiment_id", ondelete="CASCADE"), primary_key=True)
    hyperparams: Mapped[dict | None] = mapped_column(JSON)
    random_seed: Mapped[int | None] = mapped_column(Integer)
    environment: Mapped[str | None] = mapped_column(String(500))
    code_version: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())
