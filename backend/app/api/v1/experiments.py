"""实验接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.experiment import Experiment, ExperimentMetric
from app.models.dataset_version import DatasetVersion
from app.schemas.experiment import ExperimentCreate, ExperimentOut, MetricInput, CompareResult
from app.schemas.common import success

router = APIRouter(prefix="/experiments", tags=["实验"])


@router.get("")
def list_experiments(project_id: int | None = None, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    q = db.query(Experiment)
    if project_id:
        q = q.filter(Experiment.project_id == project_id)
    exps = q.order_by(Experiment.created_at.desc()).all()
    return success(data=[ExperimentOut.model_validate(e).model_dump() for e in exps])


@router.post("")
def create_experiment(req: ExperimentCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == req.version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    if v.status != "released":
        raise HTTPException(status_code=409, detail="只能引用已发布的版本")
    e = Experiment(
        project_id=req.project_id, version_id=req.version_id,
        name=req.name, description=req.description,
        status="running", created_by=user.user_id,
    )
    db.add(e)
    db.commit()
    return success(data=ExperimentOut.model_validate(e).model_dump())


@router.post("/metrics")
def add_metrics(req: MetricInput, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    e = db.query(Experiment).filter(Experiment.experiment_id == req.experiment_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="实验不存在")
    for m in req.metrics:
        metric = ExperimentMetric(
            experiment_id=req.experiment_id,
            metric_name=m.metric_name, split=m.split, metric_value=m.metric_value,
        )
        db.add(metric)
    e.status = "completed"
    db.commit()
    return success(data={"experiment_id": e.experiment_id, "status": e.status, "metric_count": len(req.metrics)})


@router.get("/{experiment_id}/metrics")
def get_metrics(experiment_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    metrics = db.query(ExperimentMetric).filter(ExperimentMetric.experiment_id == experiment_id).all()
    return success(data=[{
        "metric_name": m.metric_name, "split": m.split,
        "metric_value": float(m.metric_value),
    } for m in metrics])


@router.get("/compare")
def compare_experiments(a: int, b: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """调用存储过程 sp_compare_experiment 对比两个实验指标"""
    result = db.execute(text("CALL sp_compare_experiment(:a, :b)"), {"a": a, "b": b}).mappings().all()
    data = [CompareResult(
        exp_a_id=r["exp_a_id"], exp_b_id=r["exp_b_id"],
        metric_name=r["metric_name"], split=r["split"],
        value_a=float(r["value_a"]), value_b=float(r["value_b"]),
        diff=float(r["diff"]),
        pct_change=float(r["pct_change"]) if r["pct_change"] is not None else None,
    ).model_dump() for r in result]
    return success(data=data)
