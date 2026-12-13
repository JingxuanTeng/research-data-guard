"""修复接口"""
import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.models.sample_record import SampleRecord, SampleRecordHist
from app.models.quality_rule import QualityIssue
from app.models.repair_record import RepairRecord
from app.models.audit_log import AuditLog
from app.schemas.version import RepairRequest, VersionOut
from app.schemas.common import success

router = APIRouter(prefix="/repairs", tags=["数据修复"])


@router.post("")
def repair_and_create_version(req: RepairRequest, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """修复异常并生成新版本（全量快照 + 变更）"""
    issue = db.query(QualityIssue).filter(QualityIssue.issue_id == req.issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="异常不存在")
    if issue.status != "open":
        raise HTTPException(status_code=409, detail=f"异常状态为{issue.status}，无法修复")

    from_version = db.query(DatasetVersion).filter(DatasetVersion.version_id == issue.version_id).first()

    # 创建新版本（全量快照）
    new_version = DatasetVersion(
        dataset_id=from_version.dataset_id,
        version_no=req.new_version_no,
        parent_version_id=from_version.version_id,
        status="draft",
        sample_count=from_version.sample_count,
        issue_open_count=0,
        created_by=user.user_id,
    )
    db.add(new_version)
    db.flush()

    # 复制全量样本
    old_samples = db.query(SampleRecord).filter(SampleRecord.version_id == from_version.version_id).all()
    new_sample_map = {}
    for s in old_samples:
        new_s = SampleRecord(
            version_id=new_version.version_id,
            sample_no=s.sample_no,
            image_path=s.image_path,
            label=s.label,
            bbox_json=s.bbox_json,
            is_valid=s.is_valid,
        )
        db.add(new_s)
        db.flush()
        new_sample_map[s.sample_no] = new_s

    # 应用修复
    target = new_sample_map.get(req.sample_no)
    if not target:
        raise HTTPException(status_code=404, detail=f"样本{req.sample_no}不存在")

    old_val = getattr(target, req.field_name, None)
    if req.field_name == "bbox_json":
        try:
            new_val = json.loads(req.new_value)
        except json.JSONDecodeError:
            new_val = req.new_value
        old_val = json.dumps(old_val) if old_val else None
    else:
        new_val = req.new_value

    setattr(target, req.field_name, new_val)
    target.is_valid = 1

    # 记录变更历史
    hist = SampleRecordHist(
        sample_id=target.sample_id,
        version_id=new_version.version_id,
        field_name=req.field_name,
        old_value=str(old_val) if old_val is not None else None,
        new_value=str(new_val) if new_val is not None else None,
    )
    db.add(hist)
    db.flush()

    # 创建修复记录（触发器会回写issue状态）
    repair = RepairRecord(
        from_version_id=from_version.version_id,
        to_version_id=new_version.version_id,
        issue_id=issue.issue_id,
        operator_id=user.user_id,
        repair_detail=req.repair_detail,
    )
    db.add(repair)

    # 审计
    audit = AuditLog(
        operator_id=user.user_id, entity_type="version",
        entity_id=new_version.version_id, action="repair_create",
        detail=f"修复异常#{issue.issue_id}，创建新版本{req.new_version_no}",
    )
    db.add(audit)
    db.commit()

    return success(data={
        "new_version": VersionOut.model_validate(new_version).model_dump(),
        "repair_id": repair.repair_id,
        "hist_id": hist.hist_id,
    })


@router.get("/version/{version_id}")
def list_repairs_by_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    repairs = db.query(RepairRecord).filter(RepairRecord.from_version_id == version_id).all()
    return success(data=[{
        "repair_id": r.repair_id,
        "from_version_id": r.from_version_id,
        "to_version_id": r.to_version_id,
        "issue_id": r.issue_id,
        "operator_id": r.operator_id,
        "repair_detail": r.repair_detail,
        "created_at": str(r.created_at),
    } for r in repairs])
