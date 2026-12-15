"""导入与质检相关 DTO"""
from pydantic import BaseModel
import datetime


class ImportBatchOut(BaseModel):
    batch_id: int
    dataset_id: int
    operator_id: int
    status: str
    file_count: int
    record_count: int
    error_msg: str | None
    created_at: datetime.datetime
    class Config:
        from_attributes = True


class QualityIssueOut(BaseModel):
    issue_id: int
    version_id: int
    rule_id: int
    sample_no: str | None
    severity: str
    status: str
    detail: str | None
    repaired_in_version_id: int | None
    detected_at: datetime.datetime
    class Config:
        from_attributes = True


class PrecheckResult(BaseModel):
    valid: bool
    total_rows: int
    issues: list[QualityIssueOut] = []
    error_msg: str | None = None


class QualityCheckRunOut(BaseModel):
    """质检运行记录（体检报告历史）。"""
    run_id: int
    version_id: int
    dataset_id: int
    score: float | None
    sample_total: int
    distinct_issue_samples: int
    issue_count: int
    rule_breakdown: dict | None
    triggered_by: str
    run_at: datetime.datetime
    class Config:
        from_attributes = True


class QualityCheckResult(BaseModel):
    """质检执行结果：得分 + 运行记录 ID + 明细。"""
    score: float | None
    run_id: int | None
    issues: list[QualityIssueOut] = []
