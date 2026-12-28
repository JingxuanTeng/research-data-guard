"""版本管理接口"""
import io
import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.reproduction import write_samples
from app.core.deps import get_current_user
from app.core.permissions import ROLE_RANK, require_dataset_role, require_project_role, require_version_role, version_project_id
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.models.audit_log import AuditLog
from app.models.project import ProjectMember
from app.models.quality_rule import QualityCheckRun
from app.api.v1.imports import _signal_message
from app.schemas.version import VersionOut, PublishResult, RestoreRequest
from app.schemas.common import success

router = APIRouter(prefix="/versions", tags=["版本管理"])


@router.get("/dataset/{dataset_id}")
def list_versions(dataset_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    require_dataset_role(db, user, dataset_id, "viewer")
    versions = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id) \
        .order_by(DatasetVersion.created_at.desc()).all()
    return success(data=[VersionOut.model_validate(v).model_dump() for v in versions])


@router.get("/diff")
def diff_versions(
    a: int,
    b: int,
    detailed: bool = False,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """两个版本的样本差异：调用存储过程 sp_version_diff（新增/删除/变更）"""
    versions = []
    for vid in (a, b):
        v = db.get(DatasetVersion, vid)
        if not v:
            raise HTTPException(status_code=404, detail=f"版本{vid}不存在")
        require_version_role(db, user, vid, "viewer")
        versions.append(v)
    if versions[0].dataset_id != versions[1].dataset_id:
        raise HTTPException(status_code=422, detail="只能对比同一个数据集的版本")
    if detailed:
        # 与旧存储过程兼容，额外比较路径、有效性及大小写变化。只传回差异行。
        rows = db.execute(text("""
            WITH old_rows AS (SELECT * FROM sample_record WHERE version_id = :a),
                 new_rows AS (SELECT * FROM sample_record WHERE version_id = :b),
                 identifiers AS (
                    SELECT sample_no FROM old_rows UNION SELECT sample_no FROM new_rows
                 )
            SELECT CASE WHEN a.sample_id IS NULL THEN 'added'
                        WHEN b.sample_id IS NULL THEN 'removed' ELSE 'changed' END AS diff_type,
                   k.sample_no, a.label label_a, b.label label_b,
                   a.image_path path_a, b.image_path path_b,
                   CAST(a.bbox_json AS CHAR) bbox_a, CAST(b.bbox_json AS CHAR) bbox_b,
                   a.numeric_value numeric_a, b.numeric_value numeric_b,
                   a.is_valid valid_a, b.is_valid valid_b
              FROM identifiers k
              LEFT JOIN old_rows a ON a.sample_no = k.sample_no
              LEFT JOIN new_rows b ON b.sample_no = k.sample_no
             WHERE a.sample_id IS NULL OR b.sample_id IS NULL
                OR NOT (BINARY a.label <=> BINARY b.label)
                OR NOT (BINARY a.image_path <=> BINARY b.image_path)
                OR NOT (a.bbox_json <=> b.bbox_json)
                OR NOT (a.numeric_value <=> b.numeric_value)
                OR a.is_valid <> b.is_valid
             ORDER BY k.sample_no
        """), {"a": a, "b": b}).mappings().all()
        return success(data=[dict(row) for row in rows])
    rows = db.execute(text("CALL sp_version_diff(:a, :b)"), {"a": a, "b": b}).mappings().all()
    return success(data=[dict(r) for r in rows])


@router.get("/{version_id}/quality-profile")
def quality_profile(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """直接评估标注快照，不受异常处理状态影响。两个版本共用当前标签字典。"""
    v = db.get(DatasetVersion, version_id)
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "viewer")
    rows = db.execute(text("""
        WITH sample_checks AS (
            SELECT s.version_id,
                   TRIM(s.sample_no) <> '' AS has_id,
                   COALESCE(TRIM(s.label), '') <> '' AND
                     (COALESCE(d.allowed_values, '') = '' OR
                      FIND_IN_SET(TRIM(s.label), d.allowed_values) > 0) AS label_ok,
                   COALESCE(TRIM(s.image_path), '') <> '' AS has_path,
                   s.is_valid = 1 AS marked_valid
              FROM sample_record s
              LEFT JOIN dataset_schema d ON d.dataset_id = :ds AND d.field_name = 'label'
             WHERE s.version_id IN (:vid, :parent)
        )
        SELECT v.version_id, v.version_no, COUNT(c.version_id) AS total,
               COUNT(CASE WHEN has_id AND label_ok AND has_path AND marked_valid THEN 1 END) AS passed,
               COUNT(CASE WHEN NOT has_id THEN 1 END) AS missing_id,
               COUNT(CASE WHEN NOT label_ok THEN 1 END) AS invalid_label,
               COUNT(CASE WHEN NOT has_path THEN 1 END) AS missing_path,
               COUNT(CASE WHEN NOT marked_valid THEN 1 END) AS invalid_flag
          FROM dataset_version v LEFT JOIN sample_checks c ON c.version_id = v.version_id
         WHERE v.dataset_id = :ds AND v.version_id IN (:vid, :parent)
         GROUP BY v.version_id, v.version_no
    """), {"ds": v.dataset_id, "vid": version_id, "parent": v.parent_version_id}).mappings()
    profiles = {}
    for row in rows:
        score = round(100 * row.passed / row.total, 1) if row.total else None
        profiles[row.version_id] = dict(row, score=score)
    return success(data={"current": profiles[version_id], "parent": profiles.get(v.parent_version_id),
                         "dataset_id": v.dataset_id, "status": v.status})


@router.get("/{version_id}")
def get_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "viewer")
    return success(data=VersionOut.model_validate(v).model_dump())


@router.get("/{version_id}/summary")
def get_version_summary(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """使用视图 v_version_summary 获取版本摘要"""
    result = db.execute(text(
        "SELECT * FROM v_version_summary WHERE version_id = :vid"
    ), {"vid": version_id}).mappings().first()
    if not result:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "viewer")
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


@router.get("/{version_id}/publish-readiness")
def publish_readiness(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    project_id = version_project_id(db, version_id)
    if project_id is None:
        raise HTTPException(404, "版本不存在")
    require_project_role(db, user, project_id, "viewer")
    row = db.execute(text("SELECT * FROM v_publish_readiness WHERE version_id=:vid"),
                     {"vid": version_id}).mappings().one()
    rank = ROLE_RANK["owner"]
    if user.role != "admin":
        member = db.get(ProjectMember, (project_id, user.user_id))
        rank = ROLE_RANK.get(member.role, 0) if member else 0
    return success(data={
        **dict(row), "can_publish": rank >= ROLE_RANK["reviewer"],
        "can_check": rank >= ROLE_RANK["editor"],
    })


@router.post("/{version_id}/publish")
def publish_version(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """调用存储过程 sp_publish_version 发布版本"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    # 发布属于审核动作，需要 reviewer 及以上
    require_version_role(db, user, version_id, "reviewer")

    try:
        db.execute(text("CALL sp_publish_version(:vid, :oid)"),
                    {"vid": version_id, "oid": user.user_id})
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=_signal_message(e, "发布失败，请刷新版本并检查发布条件"))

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

    require_version_role(db, user, version_id, "viewer")
    buf = io.StringIO()
    write_samples(db, version_id, buf)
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
    require_version_role(db, user, version_id, "viewer")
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
