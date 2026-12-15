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


class SchemaCreate(BaseModel):
    field_name: str
    field_type: str = "string"
    required: int = 0
    allowed_values: str | None = None


class SchemaUpdate(BaseModel):
    field_type: str | None = None
    required: int | None = None
    allowed_values: str | None = None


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
    enabled: int = 1
    threshold: str | None = None
    class Config:
        from_attributes = True


class QualityRuleUpdate(BaseModel):
    """规则更新：全部字段可选，用于启用/停用/调阈值/改参数。"""
    rule_name: str | None = None
    rule_type: str | None = None
    field_name: str | None = None
    params: str | None = None
    severity: str | None = None
    enabled: int | None = None
    threshold: str | None = None
