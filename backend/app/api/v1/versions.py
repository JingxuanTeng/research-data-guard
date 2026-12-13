"""版本管理接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.models.audit_log import AuditLog
from app.schemas.version import VersionOut, PublishResult
from app.schemas.common import success

router = APIRouter(prefix="/versions", tags=["版本管理"])


@router.get("/dataset/{dataset_id}")
def list_versions(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    versions = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id) \
        .order_by(DatasetVersion.created_at.desc()).all()
    return success(data=[VersionOut.model_validate(v).model_dump() for v in versions])


@router.get("/{version_id}")
def get_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    return success(data=VersionOut.model_validate(v).model_dump())


@router.get("/{version_id}/summary")
def get_version_summary(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """使用视图 v_version_summary 获取版本摘要"""
    result = db.execute(text(
        "SELECT * FROM v_version_summary WHERE version_id = :vid"
    ), {"vid": version_id}).mappings().first()
    if not result:
        raise HTTPException(status_code=404, detail="版本不存在")
    return success(data=dict(result))


@router.post("/{version_id}/publish")
def publish_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """调用存储过程 sp_publish_version 发布版本"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")

    if v.status != "draft":
        raise HTTPException(status_code=409, detail=f"版本状态为{v.status}，无法发布")

    if v.issue_open_count > 0:
        raise HTTPException(status_code=409, detail=f"存在{v.issue_open_count}个未解决的open异常，无法发布")

    try:
        db.execute(text("CALL sp_publish_version(:vid, :oid)"),
                    {"vid": version_id, "oid": user.user_id})
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"发布失败: {str(e)}")

    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    return success(data=PublishResult(
        success=True, version_id=v.version_id, version_no=v.version_no,
        message=f"版本{v.version_no}发布成功",
    ).model_dump())


@router.get("/{version_id}/samples")
def list_samples(
    version_id: int,
    page: int = 1,
    size: int = 20,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    from app.models.sample_record import SampleRecord
    from app.schemas.version import SampleRecordOut
    offset = (page - 1) * size
    samples = db.query(SampleRecord).filter(SampleRecord.version_id == version_id) \
        .offset(offset).limit(size).all()
    total = db.query(SampleRecord).filter(SampleRecord.version_id == version_id).count()
    return success(data={
        "items": [SampleRecordOut.model_validate(s).model_dump() for s in samples],
        "total": total, "page": page, "size": size,
    })
