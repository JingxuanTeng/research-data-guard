"""版本与修复相关 DTO"""
from pydantic import BaseModel
import datetime


class VersionOut(BaseModel):
    version_id: int
    dataset_id: int
    version_no: str
    parent_version_id: int | None
    status: str
    sample_count: int
    issue_open_count: int
    published_at: datetime.datetime | None
    created_by: int
    created_at: datetime.datetime
    class Config:
        from_attributes = True


class VersionSummary(BaseModel):
    version_id: int
    dataset_id: int
    version_no: str
    status: str
    sample_count: int
    issue_open_count: int
    published_at: datetime.datetime | None
    parent_version_id: int | None
    experiment_count: int
    open_issue_count: int


class PublishResult(BaseModel):
    success: bool
    version_id: int
    version_no: str
    message: str


class RepairRequest(BaseModel):
    issue_id: int
    new_version_no: str
    sample_no: str
    field_name: str
    new_value: str
    repair_detail: str | None = None


class SampleRecordOut(BaseModel):
    sample_id: int
    version_id: int
    sample_no: str
    image_path: str | None
    label: str | None
    bbox_json: dict | None
    is_valid: int
    class Config:
        from_attributes = True
