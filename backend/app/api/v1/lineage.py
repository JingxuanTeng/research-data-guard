"""按版本、异常样本追踪下游快照及实验引用。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import bindparam, text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.core.permissions import require_version_role
from app.models.sample_record import SampleRecord
from app.models.dataset import Dataset
from app.models.project import ProjectMember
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
        ), experiment_inputs AS (
            SELECT experiment_id, version_id, purpose FROM experiment_version
            UNION ALL
            SELECT e.experiment_id, e.version_id, 'train'
              FROM experiment e
             WHERE NOT EXISTS (
                 SELECT 1 FROM experiment_version ev WHERE ev.experiment_id = e.experiment_id
             )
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
        )
        SELECT 'version' AS node_type, version_id AS node_id, depth, path, parent_id,
               CONCAT(version_no, ' (', status, ')') AS label, sample_state, NULL AS purpose
          FROM snapshots
        UNION ALL
        SELECT 'experiment', e.experiment_id, t.depth + 1, CONCAT(t.path, ' > ', e.name),
               t.version_id, e.name, t.sample_state, ei.purpose
          FROM snapshots t JOIN experiment_inputs ei ON ei.version_id = t.version_id
          JOIN experiment e ON e.experiment_id = ei.experiment_id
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


def _sample_assessment(row) -> tuple[str, str, str]:
    status = row["issue_status"]
    severity = row["severity"]
    has_experiment = row["experiment_id"] is not None
    if row["review_status"] == "closed":
        return "低", "复核已结案", "查看复核记录中的处理依据与指标快照"
    if status == "open" or (status == "repaired" and has_experiment):
        risk = "高" if severity == "high" else "中"
        if status == "repaired":
            return risk, "历史输入待复核", "实验仍使用含原异常的旧快照，建议用修复后的版本复跑并对比指标"
        return risk, "存在未解决异常", "复核该样本及关联实验，修复后重新质检"
    if status == "repaired":
        return "低", "已创建修复版本", "在修复版本查看复检结果"
    if status == "waived":
        return "低", "已豁免", "查看该版本的异常豁免记录"
    if row["quality_run_id"] is not None:
        return "无", "本版本已质检", "当前样本无异常记录，可核对对应的质检批次"
    return "未知", "暂无质检记录", "对该版本运行质检后再评估"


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

    samples_query = (
        db.query(SampleRecord)
        .join(DatasetVersion, DatasetVersion.version_id == SampleRecord.version_id)
        .join(Dataset, Dataset.dataset_id == DatasetVersion.dataset_id)
        .filter(SampleRecord.sample_no == sample_no)
    )
    if user.role != "admin":
        samples_query = samples_query.join(
            ProjectMember, ProjectMember.project_id == Dataset.project_id,
        ).filter(ProjectMember.user_id == user.user_id)
    samples = samples_query.order_by(SampleRecord.version_id).all()
    if not samples:
        raise HTTPException(status_code=404, detail="样本不存在")

    version_ids = sorted({s.version_id for s in samples})
    s0 = samples[0]

    chain_rows = db.execute(text("""
        WITH RECURSIVE chain AS (
          SELECT version_id, parent_version_id, version_no, status, 0 AS depth
            FROM dataset_version WHERE version_id IN :version_ids
          UNION ALL
          SELECT v.version_id, v.parent_version_id, v.version_no, v.status, c.depth + 1
            FROM dataset_version v
            JOIN chain c
              ON v.parent_version_id = c.version_id OR v.version_id = c.parent_version_id
           WHERE c.depth < 6
        )
        SELECT DISTINCT version_id, parent_version_id, version_no, status
          FROM chain ORDER BY version_id
    """).bindparams(bindparam("version_ids", expanding=True)), {"version_ids": version_ids}).mappings().all()

    impact_rows = db.execute(text("""
        SELECT vis.version_id, vis.version_no, vis.version_status,
               vis.experiment_id, vis.experiment_name,
               vis.issue_id, vis.severity, vis.issue_status,
               vis.repair_id, vis.repaired_to_version_id, review.status AS review_status,
               COALESCE(ev.purpose, CASE WHEN vis.experiment_id IS NOT NULL THEN 'train' END) AS purpose,
               (SELECT MAX(run_id) FROM quality_check_run WHERE version_id = vis.version_id) AS quality_run_id
          FROM v_impact_sample vis
          LEFT JOIN experiment_review review
            ON review.repair_id = vis.repair_id AND review.experiment_id = vis.experiment_id
          LEFT JOIN experiment_version ev
            ON ev.version_id = vis.version_id AND ev.experiment_id = vis.experiment_id
         WHERE vis.sample_no = :sn AND vis.version_id IN :version_ids
         ORDER BY vis.version_id, vis.experiment_id, vis.issue_id
    """).bindparams(bindparam("version_ids", expanding=True)), {
        "sn": sample_no, "version_ids": version_ids,
    }).mappings().all()

    impact: list[dict] = []
    for r in impact_rows:
        status = r["issue_status"]
        if filter == "open" and status != "open":
            continue
        if filter == "resolved" and status != "repaired":
            continue
        risk, assessment, suggestion = _sample_assessment(r)
        impact.append({
            "version_id": r["version_id"],
            "version_no": r["version_no"],
            "experiment_id": r["experiment_id"],
            "experiment_name": r["experiment_name"],
            "issue_id": r["issue_id"],
            "severity": r["severity"],
            "issue_status": status,
            "repair_id": r["repair_id"],
            "review_status": r["review_status"],
            "repaired_to_version_id": r["repaired_to_version_id"],
            "purpose": r["purpose"],
            "quality_run_id": r["quality_run_id"],
            "risk": risk,
            "assessment": assessment,
            "suggestion": suggestion,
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
