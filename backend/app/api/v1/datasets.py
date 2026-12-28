"""数据集接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import allowed_project_ids, require_project_role, require_dataset_role
from app.models.sys_user import SysUser
from app.models.dataset import Dataset, DatasetSchema
from app.models.quality_rule import QualityRule
from app.schemas.dataset import (
    DatasetCreate, DatasetOut, SchemaOut, SchemaCreate, SchemaUpdate,
    QualityRuleCreate, QualityRuleOut, QualityRuleUpdate,
)
from app.schemas.common import success

router = APIRouter(prefix="/datasets", tags=["数据集"])

FIELD_TYPES = {"string", "number", "json", "label"}
RULE_TYPES = {"required", "unique", "range", "enum", "format",
              "json_format", "class_imbalance", "referential_integrity"}
SEVERITIES = {"high", "medium", "low"}


@router.get("")
def list_datasets(project_id: int | None = None, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    pids = allowed_project_ids(db, user)
    if project_id is not None:
        require_project_role(db, user, project_id, "viewer")
    q = db.query(Dataset)
    if pids is not None:
        if not pids:
            return success(data=[])
        q = q.filter(Dataset.project_id.in_(pids))
    if project_id:
        q = q.filter(Dataset.project_id == project_id)
    datasets = q.all()
    return success(data=[DatasetOut.model_validate(d).model_dump() for d in datasets])


@router.post("")
def create_dataset(req: DatasetCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    require_project_role(db, user, req.project_id, "editor")
    d = Dataset(project_id=req.project_id, name=req.name, description=req.description)
    db.add(d)
    db.commit()
    return success(data=DatasetOut.model_validate(d).model_dump())


@router.get("/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    d = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="数据集不存在")
    require_dataset_role(db, user, dataset_id, "viewer")
    return success(data=DatasetOut.model_validate(d).model_dump())


@router.get("/{dataset_id}/schema")
def get_schema(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    if not db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first():
        raise HTTPException(status_code=404, detail="数据集不存在")
    require_dataset_role(db, user, dataset_id, "viewer")
    schemas = db.query(DatasetSchema).filter(DatasetSchema.dataset_id == dataset_id).all()
    return success(data=[SchemaOut.model_validate(s).model_dump() for s in schemas])


@router.post("/{dataset_id}/schema")
def add_schema_field(dataset_id: int, req: SchemaCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """新增字段字典。字段名在数据集内唯一，类型受 ENUM 约束。"""
    if not db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first():
        raise HTTPException(status_code=404, detail="数据集不存在")
    require_dataset_role(db, user, dataset_id, "editor")
    if req.field_type not in FIELD_TYPES:
        raise HTTPException(status_code=422, detail=f"字段类型非法，可选: {sorted(FIELD_TYPES)}")
    if db.query(DatasetSchema).filter(
        DatasetSchema.dataset_id == dataset_id, DatasetSchema.field_name == req.field_name
    ).first():
        raise HTTPException(status_code=409, detail=f"字段{req.field_name}已存在")

    s = DatasetSchema(
        dataset_id=dataset_id, field_name=req.field_name, field_type=req.field_type,
        required=req.required, allowed_values=req.allowed_values,
    )
    db.add(s)
    db.commit()
    return success(data=SchemaOut.model_validate(s).model_dump())


@router.put("/{dataset_id}/schema/{schema_id}")
def update_schema_field(dataset_id: int, schema_id: int, req: SchemaUpdate,
                        db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    s = db.query(DatasetSchema).filter(
        DatasetSchema.schema_id == schema_id, DatasetSchema.dataset_id == dataset_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="字段不存在")
    require_dataset_role(db, user, dataset_id, "editor")
    if req.field_type is not None:
        if req.field_type not in FIELD_TYPES:
            raise HTTPException(status_code=422, detail=f"字段类型非法，可选: {sorted(FIELD_TYPES)}")
        s.field_type = req.field_type
    if req.required is not None:
        s.required = req.required
    if req.allowed_values is not None:
        s.allowed_values = req.allowed_values
    db.commit()
    return success(data=SchemaOut.model_validate(s).model_dump())


@router.delete("/{dataset_id}/schema/{schema_id}")
def delete_schema_field(dataset_id: int, schema_id: int,
                        db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    s = db.query(DatasetSchema).filter(
        DatasetSchema.schema_id == schema_id, DatasetSchema.dataset_id == dataset_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="字段不存在")
    require_dataset_role(db, user, dataset_id, "editor")
    db.delete(s)
    db.commit()
    return success(data={"deleted": schema_id})


@router.post("/{dataset_id}/rules")
def add_rule(dataset_id: int, req: QualityRuleCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    if not db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first():
        raise HTTPException(status_code=404, detail="数据集不存在")
    require_dataset_role(db, user, dataset_id, "editor")
    r = QualityRule(
        dataset_id=dataset_id, rule_name=req.rule_name, rule_type=req.rule_type,
        field_name=req.field_name, params=req.params, severity=req.severity)
    db.add(r)
    db.commit()
    return success(data=QualityRuleOut.model_validate(r).model_dump())


@router.get("/{dataset_id}/rules")
def list_rules(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    if not db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first():
        raise HTTPException(status_code=404, detail="数据集不存在")
    require_dataset_role(db, user, dataset_id, "viewer")
    rules = db.query(QualityRule).filter(QualityRule.dataset_id == dataset_id).all()
    return success(data=[QualityRuleOut.model_validate(r).model_dump() for r in rules])


@router.put("/{dataset_id}/rules/{rule_id}")
def update_rule(dataset_id: int, rule_id: int, req: QualityRuleUpdate,
                db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """更新质检规则（启用/停用/阈值/参数等，字段级可选更新）。"""
    r = db.query(QualityRule).filter(
        QualityRule.rule_id == rule_id, QualityRule.dataset_id == dataset_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="规则不存在")
    require_dataset_role(db, user, dataset_id, "editor")

    if req.rule_name is not None:
        r.rule_name = req.rule_name
    if req.rule_type is not None:
        if req.rule_type not in RULE_TYPES:
            raise HTTPException(status_code=422, detail=f"规则类型非法，可选: {sorted(RULE_TYPES)}")
        r.rule_type = req.rule_type
    if req.field_name is not None:
        r.field_name = req.field_name
    if req.params is not None:
        r.params = req.params
    if req.severity is not None:
        if req.severity not in SEVERITIES:
            raise HTTPException(status_code=422, detail=f"严重度非法，可选: {sorted(SEVERITIES)}")
        r.severity = req.severity
    if req.enabled is not None:
        if req.enabled not in (0, 1):
            raise HTTPException(status_code=422, detail="enabled 取值非法，仅允许 0 或 1")
        r.enabled = req.enabled
    if req.threshold is not None:
        r.threshold = req.threshold

    db.commit()
    return success(data=QualityRuleOut.model_validate(r).model_dump())


@router.delete("/{dataset_id}/rules/{rule_id}")
def delete_rule(dataset_id: int, rule_id: int,
                db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """删除质检规则。已被历史异常引用的规则不能删除（外键 quality_issue.rule_id）。"""
    r = db.query(QualityRule).filter(
        QualityRule.rule_id == rule_id, QualityRule.dataset_id == dataset_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="规则不存在")
    require_dataset_role(db, user, dataset_id, "editor")
    from app.models.quality_rule import QualityIssue
    used = db.query(QualityIssue).filter(QualityIssue.rule_id == rule_id).first()
    if used:
        raise HTTPException(status_code=409, detail="该规则已被历史异常引用，不能删除")
    db.delete(r)
    db.commit()
    return success(data={"deleted": rule_id})
