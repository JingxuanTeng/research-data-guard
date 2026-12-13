"""数据集相关 DTO"""
from pydantic import BaseModel
import datetime


class DatasetCreate(BaseModel):
    project_id: int
    name: str
    description: str | None = None


class DatasetOut(BaseModel):
    dataset_id: int
    project_id: int
    name: str
    description: str | None
    created_at: datetime.datetime
    class Config:
        from_attributes = True


class SchemaOut(BaseModel):
    schema_id: int
    dataset_id: int
    field_name: str
    field_type: str
    required: int
    allowed_values: str | None
    class Config:
        from_attributes = True


class QualityRuleCreate(BaseModel):
    dataset_id: int
    rule_name: str
    rule_type: str
    field_name: str
    params: str | None = None
    severity: str = "medium"


class QualityRuleOut(BaseModel):
    rule_id: int
    dataset_id: int
    rule_name: str
    rule_type: str
    field_name: str
    params: str | None
    severity: str
    class Config:
        from_attributes = True
