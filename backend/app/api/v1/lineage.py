"""按版本、异常样本追踪下游快照及实验引用。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.core.permissions import require_version_role
from app.models.quality_rule import QualityIssue
from app.schemas.common import success

router = APIRouter(prefix="/lineage", tags=["血缘追踪"])


@router.get("/impact")
def impact_trace(
    version_id: int, issue_id: int | None = None,
    db: Session = Depends(get_db), user: SysUser = Depends(get_current_user),
):
    """同数据集版本树和引用实验。可按异常样本核对各版本快照。"""
    v = db.get(DatasetVersion, version_id)
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")
    require_version_role(db, user, version_id, "viewer")
    sample_no = None
    if issue_id is not None:
        issue = db.get(QualityIssue, issue_id)
        if not issue or issue.version_id != version_id:
            raise HTTPException(status_code=404, detail="该版本下不存在此异常")
        sample_no = issue.sample_no
        if not sample_no:
            raise HTTPException(status_code=422, detail="此异常缺少样本编号，请按版本追踪")

    sql = text("""
        WITH RECURSIVE tree AS (
            SELECT version_id, version_no, status, 0 AS depth,
                   CAST(NULL AS UNSIGNED) AS parent_id, CAST(version_no AS CHAR(1024)) AS path
              FROM dataset_version WHERE version_id = :vid
            UNION ALL
            SELECT v.version_id, v.version_no, v.status, t.depth + 1,
                   t.version_id, CONCAT(t.path, ' > ', v.version_no)
              FROM tree t JOIN dataset_version v ON v.parent_version_id = t.version_id
             WHERE v.dataset_id = :ds AND t.depth < 32
        ), snapshots AS (
            SELECT t.*,
                   CASE WHEN :sn IS NULL THEN NULL
                        WHEN src.sample_id IS NULL THEN 'unknown'
                        WHEN s.sample_id IS NULL THEN 'absent'
                        WHEN (BINARY s.label <=> BINARY src.label)
                         AND (BINARY s.image_path <=> BINARY src.image_path)
                         AND (s.bbox_json <=> src.bbox_json)
                         AND s.is_valid = src.is_valid THEN 'same'
                        ELSE 'changed' END AS sample_state
              FROM tree t
              LEFT JOIN sample_record s ON s.version_id = t.version_id AND s.sample_no = :sn
              LEFT JOIN sample_record src ON src.version_id = :vid AND src.sample_no = :sn
        )
        SELECT 'version' AS node_type, version_id AS node_id, depth, path, parent_id,
               CONCAT(version_no, ' (', status, ')') AS label, sample_state
          FROM snapshots
        UNION ALL
        SELECT 'experiment', e.experiment_id, t.depth + 1, CONCAT(t.path, ' > ', e.name),
               t.version_id, e.name, t.sample_state
          FROM snapshots t JOIN experiment e ON e.version_id = t.version_id
          JOIN dataset d ON d.dataset_id = :ds AND e.project_id = d.project_id
        ORDER BY depth, node_type DESC, node_id
    """)
    rows = db.execute(sql, {"vid": version_id, "ds": v.dataset_id, "sn": sample_no}).mappings()
    return success(data={
        "source_version": {"version_id": v.version_id, "version_no": v.version_no, "status": v.status},
        "issue_id": issue_id, "sample_no": sample_no,
        "nodes": [dict(row) for row in rows],
    })


@router.get("/edges")
def list_edges(db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """查询所有血缘边（视图 v_lineage_edge）"""
    result = db.execute(text("""
        SELECT edge.* FROM v_lineage_edge edge
        LEFT JOIN quality_issue i ON edge.from_type = 'issue' AND i.issue_id = edge.from_id
        JOIN dataset_version v ON v.version_id = COALESCE(i.version_id, edge.from_id)
        JOIN dataset d ON d.dataset_id = v.dataset_id
        WHERE :admin = 1 OR EXISTS (
            SELECT 1 FROM project_member m WHERE m.project_id = d.project_id AND m.user_id = :uid
        )
    """), {"admin": user.role == "admin", "uid": user.user_id}).mappings().all()
    return success(data=[dict(r) for r in result])
