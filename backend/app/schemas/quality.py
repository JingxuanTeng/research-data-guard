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
