"""质检规则表 + 异常明细表 + 质检运行记录表 ORM"""
from decimal import Decimal
from sqlalchemy import BigInteger, String, Enum, DateTime, ForeignKey, Integer, SmallInteger, JSON, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class QualityRule(Base):
    __tablename__ = "quality_rule"
    rule_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset.dataset_id", ondelete="CASCADE"), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_type: Mapped[str] = mapped_column(
        Enum("required", "unique", "range", "enum", "format",
             "json_format", "class_imbalance", "referential_integrity"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    params: Mapped[str | None] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(Enum("high", "medium", "low"), default="medium")
    enabled: Mapped[int] = mapped_column(SmallInteger, default=1)
    threshold: Mapped[str | None] = mapped_column(String(200))

    issues: Mapped[list["QualityIssue"]] = relationship(back_populates="rule")


class QualityIssue(Base):
    __tablename__ = "quality_issue"
    issue_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id", ondelete="CASCADE"), nullable=False)
    rule_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("quality_rule.rule_id"), nullable=False)
    sample_no: Mapped[str | None] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(Enum("high", "medium", "low"), default="medium")
    status: Mapped[str] = mapped_column(Enum("open", "repaired", "waived"), default="open")
    detail: Mapped[str | None] = mapped_column(String(500))
    repaired_in_version_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id"))
    detected_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())

    version: Mapped["DatasetVersion"] = relationship(back_populates="issues", foreign_keys=[version_id])
    rule: Mapped["QualityRule"] = relationship(back_populates="issues")


class QualityCheckRun(Base):
    """质检运行记录（体检报告历史），评分口径由 fn_quality_score 唯一决定。"""
    __tablename__ = "quality_check_run"
    run_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset_version.version_id", ondelete="CASCADE"), nullable=False)
    dataset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset.dataset_id", ondelete="CASCADE"), nullable=False)
    score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    sample_total: Mapped[int] = mapped_column(Integer, default=0)
    distinct_issue_samples: Mapped[int] = mapped_column(Integer, default=0)
    issue_count: Mapped[int] = mapped_column(Integer, default=0)
    rule_breakdown: Mapped[dict | None] = mapped_column(JSON)
    triggered_by: Mapped[str] = mapped_column(String(16), default="manual")
    run_at: Mapped[datetime.datetime] = mapped_column(DateTime, server_default=func.now())
