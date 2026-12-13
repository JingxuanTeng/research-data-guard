"""质检规则表 + 异常明细表 ORM"""
from sqlalchemy import BigInteger, String, Enum, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
import datetime


class QualityRule(Base):
    __tablename__ = "quality_rule"
    rule_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("dataset.dataset_id", ondelete="CASCADE"), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_type: Mapped[str] = mapped_column(Enum("required", "unique", "range", "enum", "format"), nullable=False)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    params: Mapped[str | None] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(Enum("high", "medium", "low"), default="medium")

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
