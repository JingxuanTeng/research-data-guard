"""实验与血缘相关 DTO"""
from pydantic import BaseModel
import datetime


class ExperimentCreate(BaseModel):
    project_id: int
    version_id: int
    name: str
    description: str | None = None


class ExperimentOut(BaseModel):
    experiment_id: int
    project_id: int
    version_id: int
    name: str
    description: str | None
    status: str
    created_by: int
    created_at: datetime.datetime
    class Config:
        from_attributes = True


class MetricItem(BaseModel):
    metric_name: str
    split: str
    metric_value: float


class MetricInput(BaseModel):
    experiment_id: int
    metrics: list[MetricItem]


class CompareResult(BaseModel):
    exp_a_id: int
    exp_b_id: int
    metric_name: str
    split: str
    value_a: float
    value_b: float
    diff: float
    pct_change: float | None


class LineageNode(BaseModel):
    node_type: str
    node_id: int
    depth: int
    path: str
    label: str | None = None


class AuditLogOut(BaseModel):
    audit_id: int
    operator_id: int
    entity_type: str
    entity_id: int
    action: str
    detail: str | None
    created_at: datetime.datetime
    class Config:
        from_attributes = True
