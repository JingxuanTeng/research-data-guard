"""按版本、异常样本追踪下游快照及实验引用。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.core.permissions import require_version_role
from app.models.sample_record import SampleRecord
from app.models.experiment import Experiment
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
                         AND (s.numeric_value <=> src.numeric_value)
                         AND s.is_valid = src.is_valid THEN 'same'
                        ELSE 'changed' END AS sample_state
              FROM tree t
              LEFT JOIN sample_record s ON s.version_id = t.version_id AND s.sample_no = :sn
              LEFT JOIN sample_record src ON src.version_id = :vid AND src.sample_no = :sn
        ), exp_links AS (
            SELECT experiment_id, version_id FROM experiment_version
            UNION
            SELECT experiment_id, version_id FROM experiment
        )
        SELECT 'version' AS node_type, version_id AS node_id, depth, path, parent_id,
               CONCAT(version_no, ' (', status, ')') AS label, sample_state
          FROM snapshots
        UNION ALL
        SELECT 'experiment', e.experiment_id, t.depth + 1, CONCAT(t.path, ' > ', e.name),
               t.version_id, e.name, t.sample_state
          FROM snapshots t
          JOIN exp_links ev ON ev.version_id = t.version_id
          JOIN experiment e ON e.experiment_id = ev.experiment_id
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


def _sample_risk(status: str | None, severity: str | None) -> str:
    if status == "open":
        return "高" if severity == "high" else "中"
    if status in ("repaired", "waived"):
        return "低"
    return "无"


def _sample_suggestion(status: str | None, severity: str | None) -> str:
    if status == "open" and severity == "high":
        return "立即修复该高严重度异常并发布新版本"
    if status == "open":
        return "复检确认或修复后发布新版本"
    if status == "repaired":
        return "已修复，无需处理"
    if status == "waived":
        return "已豁免，无需处理"
    return "无需处理"


@router.get("/sample/{sample_no}")
def sample_lineage(
    sample_no: str,
    filter: str = "all",
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """样本级影响追踪：样本出现版本链 + 关联实验/异常/修复事实（走 v_impact_sample）。"""
    if filter not in ("all", "open", "resolved"):
        raise HTTPException(status_code=422, detail="filter 取值非法，可选: all/open/resolved")

    samples = db.query(SampleRecord).filter(SampleRecord.sample_no == sample_no).all()
    if not samples:
        raise HTTPException(status_code=404, detail="样本不存在")

    version_ids = sorted({s.version_id for s in samples})
    s0 = samples[0]

    # 双向版本链（祖先 + 后代，depth<=6）：version_ids 为数据库整数，安全内联
    vids_str = ",".join(str(v) for v in version_ids)
    chain_rows = db.execute(text(f"""
        WITH RECURSIVE chain AS (
          SELECT version_id, parent_version_id, version_no, status, 0 AS depth
            FROM dataset_version WHERE version_id IN ({vids_str})
          UNION ALL
          SELECT v.version_id, v.parent_version_id, v.version_no, v.status, c.depth + 1
            FROM dataset_version v
            JOIN chain c
              ON v.parent_version_id = c.version_id OR v.version_id = c.parent_version_id
           WHERE c.depth < 6
        )
        SELECT DISTINCT version_id, parent_version_id, version_no, status
          FROM chain ORDER BY version_id
    """)).mappings().all()

    impact_rows = db.execute(text("""
        SELECT vis.version_id, vis.version_no, vis.version_status,
               vis.experiment_id, vis.experiment_name,
               vis.issue_id, vis.severity, vis.issue_status,
               vis.repair_id, vis.repaired_to_version_id
          FROM v_impact_sample vis
         WHERE vis.sample_no = :sn
         ORDER BY vis.version_id, vis.experiment_id, vis.issue_id
    """), {"sn": sample_no}).mappings().all()

    impact: list[dict] = []
    for r in impact_rows:
        status = r["issue_status"]
        if filter == "open" and status != "open":
            continue
        if filter == "resolved" and status != "repaired":
            continue
        impact.append({
            "version_id": r["version_id"],
            "version_no": r["version_no"],
            "experiment_id": r["experiment_id"],
            "experiment_name": r["experiment_name"],
            "issue_id": r["issue_id"],
            "severity": r["severity"],
            "issue_status": status,
            "repair_id": r["repair_id"],
            "repaired_to_version_id": r["repaired_to_version_id"],
            "risk": _sample_risk(status, r["severity"]),
            "suggestion": _sample_suggestion(status, r["severity"]),
        })

    return success(data={
        "sample": {
            "sample_no": sample_no,
            "label": s0.label,
            "image_path": s0.image_path,
            "version_ids": version_ids,
        },
        "versions": [dict(r) for r in chain_rows],
        "impact_rows": impact,
    })
