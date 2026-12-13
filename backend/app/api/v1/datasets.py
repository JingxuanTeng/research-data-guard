"""数据集接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset import Dataset, DatasetSchema
from app.models.quality_rule import QualityRule
from app.schemas.dataset import DatasetCreate, DatasetOut, SchemaOut, QualityRuleCreate, QualityRuleOut
from app.schemas.common import success

router = APIRouter(prefix="/datasets", tags=["数据集"])


@router.get("")
def list_datasets(project_id: int | None = None, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    q = db.query(Dataset)
    if project_id:
        q = q.filter(Dataset.project_id == project_id)
    datasets = q.all()
    return success(data=[DatasetOut.model_validate(d).model_dump() for d in datasets])


@router.post("")
def create_dataset(req: DatasetCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    d = Dataset(project_id=req.project_id, name=req.name, description=req.description)
    db.add(d)
    db.commit()
    return success(data=DatasetOut.model_validate(d).model_dump())


@router.get("/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    d = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="数据集不存在")
    return success(data=DatasetOut.model_validate(d).model_dump())


@router.get("/{dataset_id}/schema")
def get_schema(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    schemas = db.query(DatasetSchema).filter(DatasetSchema.dataset_id == dataset_id).all()
    return success(data=[SchemaOut.model_validate(s).model_dump() for s in schemas])


@router.post("/{dataset_id}/rules")
def add_rule(dataset_id: int, req: QualityRuleCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    r = QualityRule(
        dataset_id=dataset_id, rule_name=req.rule_name, rule_type=req.rule_type,
        field_name=req.field_name, params=req.params, severity=req.severity)
    db.add(r)
    db.commit()
    return success(data=QualityRuleOut.model_validate(r).model_dump())


@router.get("/{dataset_id}/rules")
def list_rules(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    rules = db.query(QualityRule).filter(QualityRule.dataset_id == dataset_id).all()
    return success(data=[QualityRuleOut.model_validate(r).model_dump() for r in rules])
