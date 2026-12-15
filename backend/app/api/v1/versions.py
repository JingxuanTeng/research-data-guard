"""版本管理接口"""
import csv
import io
import json
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_version_role
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.models.audit_log import AuditLog
from app.models.quality_rule import QualityCheckRun
from app.api.v1.imports import _signal_message
from app.schemas.version import VersionOut, PublishResult, RestoreRequest
from app.schemas.common import success

router = APIRouter(prefix="/versions", tags=["版本管理"])


@router.get("/dataset/{dataset_id}")
def list_versions(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    versions = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id) \
        .order_by(DatasetVersion.created_at.desc()).all()
    return success(data=[VersionOut.model_validate(v).model_dump() for v in versions])


@router.get("/diff")
def diff_versions(
    a: int,
    b: int,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """两个版本的样本差异：调用存储过程 sp_version_diff（新增/删除/变更）"""
    for vid in (a, b):
        if not db.query(DatasetVersion).filter(DatasetVersion.version_id == vid).first():
            raise HTTPException(status_code=404, detail=f"版本{vid}不存在")
    rows = db.execute(text("CALL sp_version_diff(:a, :b)"), {"a": a, "b": b}).mappings().all()
    return success(data=[dict(r) for r in rows])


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


@router.post("/{version_id}/restore")
def restore_version(version_id: int, req: RestoreRequest,
                    db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """历史版本恢复为 draft：克隆样本快照，parent 指向源版本（走 sp_restore_version）。"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "editor")
    if not re.fullmatch(r"V\d+\.\d+", req.new_version_no):
        raise HTTPException(status_code=422, detail="版本号格式非法，应为 V主.次（如 V1.2）")

    try:
        result = db.execute(
            text("CALL sp_restore_version(:src, :no, :op)"),
            {"src": version_id, "no": req.new_version_no, "op": user.user_id},
        )
        row = result.mappings().first()
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=_signal_message(e, "恢复版本失败"))

    return success(data=dict(row) if row else {"version_no": req.new_version_no})


@router.get("/{version_id}/quality-score")
def get_quality_score(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """版本当前质量得分：fn_quality_score 单一口径 + 最近一次质检运行明细。"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "viewer")

    row = db.execute(
        text("SELECT fn_quality_score(:vid) AS score"), {"vid": version_id}
    ).mappings().first()
    latest = db.query(QualityCheckRun).filter(
        QualityCheckRun.version_id == version_id
    ).order_by(QualityCheckRun.run_id.desc()).first()

    return success(data={
        "version_id": v.version_id,
        "version_no": v.version_no,
        "score": float(row["score"]) if row and row["score"] is not None else (
            float(v.quality_score) if v.quality_score is not None else None),
        "sample_total": latest.sample_total if latest else v.sample_count,
        "distinct_issue_samples": latest.distinct_issue_samples if latest else None,
        "issue_count": latest.issue_count if latest else v.issue_open_count,
    })


@router.post("/{version_id}/publish")
def publish_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """调用存储过程 sp_publish_version 发布版本"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    # 发布属于审核动作，需要 reviewer 及以上
    require_version_role(db, user, version_id, "reviewer")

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


@router.post("/{version_id}/archive")
def archive_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """归档版本：状态置为 archived，保留样本快照但不再参与发布/实验引用。"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "owner")
    if v.status == "archived":
        raise HTTPException(status_code=409, detail="版本已是归档状态")

    v.status = "archived"
    db.add(AuditLog(operator_id=user.user_id, entity_type="version", entity_id=version_id,
                    action="archive", detail=f"归档版本 {v.version_no}"))
    db.commit()
    return success(data={"version_id": v.version_id, "version_no": v.version_no, "status": v.status})


@router.get("/{version_id}/export")
def export_version_samples(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """导出该版本全部样本为 CSV（带 UTF-8 BOM，Excel 直接打开不乱码）。"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")

    from app.models.sample_record import SampleRecord
    samples = db.query(SampleRecord).filter(SampleRecord.version_id == version_id) \
        .order_by(SampleRecord.sample_id).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["sample_no", "image_path", "label", "bbox_json", "is_valid"])
    for s in samples:
        writer.writerow([
            s.sample_no, s.image_path or "", s.label or "",
            json.dumps(s.bbox_json, ensure_ascii=False) if s.bbox_json is not None else "",
            s.is_valid,
        ])

    content = "\ufeff" + buf.getvalue()
    filename = f"{v.version_no}-samples.csv"
    return Response(
        content=content.encode("utf-8"),
        # 仅声明 text/csv：Starlette 会按 charset 自动补 "; charset=utf-8"（写死会重复两遍）
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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
