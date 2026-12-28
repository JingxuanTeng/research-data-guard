"""实验接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import allowed_project_ids, require_project_role
from app.models.sys_user import SysUser
from app.models.experiment import Experiment, ExperimentMetric, ExperimentVersion, ExperimentConfig
from app.models.dataset_version import DatasetVersion
from app.models.dataset import Dataset
from app.schemas.experiment import (
    ExperimentCreate, ExperimentOut, MetricInput, CompareResult,
    ExperimentConfigOut,
)
from app.schemas.common import success

router = APIRouter(prefix="/experiments", tags=["实验"])

PURPOSES = {"train", "val", "test", "baseline"}


def _experiment_detail(db: Session, experiment_id: int) -> dict:
    """实验详情：基础信息 + 多版本绑定 + 复现配置。"""
    e = db.query(Experiment).filter(Experiment.experiment_id == experiment_id).first()
    if not e:
        return {}
    versions = db.query(ExperimentVersion).filter(
        ExperimentVersion.experiment_id == experiment_id
    ).order_by(ExperimentVersion.version_id).all()
    config = db.query(ExperimentConfig).filter(
        ExperimentConfig.experiment_id == experiment_id
    ).first()
    return {
        "experiment_id": e.experiment_id,
        "project_id": e.project_id,
        "version_id": e.version_id,
        "name": e.name,
        "description": e.description,
        "status": e.status,
        "created_by": e.created_by,
        "created_at": str(e.created_at),
        "versions": [{"version_id": v.version_id, "purpose": v.purpose} for v in versions],
        "config": ExperimentConfigOut.model_validate(config).model_dump() if config else None,
    }


@router.get("")
def list_experiments(project_id: int | None = None, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    pids = allowed_project_ids(db, user)
    if project_id is not None:
        require_project_role(db, user, project_id, "viewer")
    q = db.query(Experiment)
    if pids is not None:
        if not pids:
            return success(data=[])
        q = q.filter(Experiment.project_id.in_(pids))
    if project_id:
        q = q.filter(Experiment.project_id == project_id)
    exps = q.order_by(Experiment.created_at.desc()).all()
    return success(data=[ExperimentOut.model_validate(e).model_dump() for e in exps])


@router.post("")
def create_experiment(req: ExperimentCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    require_project_role(db, user, req.project_id, "editor")

    # 版本绑定：versions 优先，兼容旧 version_id 单绑定
    bindings: list[tuple[int, str]] = []
    if req.versions:
        seen: set[int] = set()
        for v in req.versions:
            if v.purpose not in PURPOSES:
                raise HTTPException(status_code=422, detail=f"用途非法，可选: {sorted(PURPOSES)}")
            if v.version_id in seen:
                raise HTTPException(status_code=422, detail=f"版本{v.version_id}重复绑定")
            seen.add(v.version_id)
            bindings.append((v.version_id, v.purpose))
    elif req.version_id:
        bindings.append((req.version_id, "train"))
    else:
        raise HTTPException(status_code=422, detail="必须提供 version_id 或 versions 列表")

    # 每个绑定版本必须存在、已发布、且属于该项目
    for vid, _purpose in bindings:
        v = db.query(DatasetVersion).filter(DatasetVersion.version_id == vid).first()
        if not v:
            raise HTTPException(status_code=404, detail=f"版本{vid}不存在")
        if v.status != "released":
            raise HTTPException(status_code=409, detail="只能引用已发布的版本")
        ds = db.query(Dataset).filter(Dataset.dataset_id == v.dataset_id).first()
        if ds and ds.project_id != req.project_id:
            raise HTTPException(status_code=400, detail=f"版本{vid}不属于该项目")

    primary_version_id = bindings[0][0]
    e = Experiment(
        project_id=req.project_id, version_id=primary_version_id,
        name=req.name, description=req.description,
        status="running", created_by=user.user_id,
    )
    db.add(e)
    db.flush()
    exp_id = e.experiment_id

    for vid, purpose in bindings:
        db.add(ExperimentVersion(experiment_id=exp_id, version_id=vid, purpose=purpose))

    if req.config:
        db.add(ExperimentConfig(
            experiment_id=exp_id,
            hyperparams=req.config.hyperparams,
            random_seed=req.config.random_seed,
            environment=req.config.environment,
            code_version=req.config.code_version,
        ))
    db.commit()

    return success(data=_experiment_detail(db, exp_id))


@router.post("/metrics")
def add_metrics(req: MetricInput, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    e = db.query(Experiment).filter(Experiment.experiment_id == req.experiment_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="实验不存在")
    require_project_role(db, user, e.project_id, "editor")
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
    e = db.query(Experiment).filter(Experiment.experiment_id == experiment_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="实验不存在")
    require_project_role(db, user, e.project_id, "viewer")
    metrics = db.query(ExperimentMetric).filter(ExperimentMetric.experiment_id == experiment_id).all()
    return success(data=[{
        "metric_name": m.metric_name, "split": m.split,
        "metric_value": float(m.metric_value),
    } for m in metrics])


@router.get("/compare")
def compare_experiments(a: int, b: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """调用存储过程 sp_compare_experiment 对比两个实验指标"""
    exp_a = db.query(Experiment).filter(Experiment.experiment_id == a).first()
    exp_b = db.query(Experiment).filter(Experiment.experiment_id == b).first()
    if not exp_a or not exp_b:
        raise HTTPException(status_code=404, detail="对比实验不存在")
    require_project_role(db, user, exp_a.project_id, "viewer")
    require_project_role(db, user, exp_b.project_id, "viewer")
    result = db.execute(text("CALL sp_compare_experiment(:a, :b)"), {"a": a, "b": b}).mappings().all()
    data = [CompareResult(
        exp_a_id=r["exp_a_id"], exp_b_id=r["exp_b_id"],
        metric_name=r["metric_name"], split=r["split"],
        value_a=float(r["value_a"]), value_b=float(r["value_b"]),
        diff=float(r["diff"]),
        pct_change=float(r["pct_change"]) if r["pct_change"] is not None else None,
    ).model_dump() for r in result]
    return success(data=data)


@router.get("/{experiment_id}")
def get_experiment(experiment_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """实验详情（含多版本绑定与复现配置）。"""
    e = db.query(Experiment).filter(Experiment.experiment_id == experiment_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="实验不存在")
    require_project_role(db, user, e.project_id, "viewer")
    return success(data=_experiment_detail(db, experiment_id))
