"""血缘追踪接口（递归CTE，答辩高潮）"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.models.sample_record import SampleRecord
from app.models.experiment import Experiment
from app.models.quality_rule import QualityIssue
from app.schemas.experiment import LineageNode
from app.schemas.common import success

router = APIRouter(prefix="/lineage", tags=["血缘追踪"])


@router.get("/impact")
def impact_trace(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """递归CTE：从指定版本出发，追踪所有受影响的下游节点（版本演进→实验引用）"""
    v = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="版本不存在")

    sql = text("""
        WITH RECURSIVE impact AS (
            SELECT CAST('version' AS CHAR(10)) AS node_type, version_id AS node_id, 0 AS depth,
                   CAST(version_no AS CHAR(200)) AS path
              FROM dataset_version WHERE version_id = :vid
            UNION ALL
            SELECT CAST(e.to_type AS CHAR(10)), e.to_id, i.depth + 1, CONCAT(i.path, ' > ', e.to_id)
              FROM impact i
              JOIN v_lineage_edge e ON e.from_type = i.node_type AND e.from_id = i.node_id
             WHERE i.depth < 6
        )
        SELECT node_type, node_id, depth, path FROM impact ORDER BY depth, node_id
    """)

    result = db.execute(sql, {"vid": version_id}).mappings().all()

    nodes = []
    for r in result:
        label = None
        if r["node_type"] == "version":
            dv = db.query(DatasetVersion).filter(DatasetVersion.version_id == r["node_id"]).first()
            label = f"{dv.version_no} ({dv.status})" if dv else None
        elif r["node_type"] == "experiment":
            exp = db.query(Experiment).filter(Experiment.experiment_id == r["node_id"]).first()
            label = exp.name if exp else None
        elif r["node_type"] == "issue":
            iss = db.query(QualityIssue).filter(QualityIssue.issue_id == r["node_id"]).first()
            label = f"Issue#{iss.issue_id} ({iss.status})" if iss else None

        nodes.append(LineageNode(
            node_type=r["node_type"], node_id=r["node_id"],
            depth=r["depth"], path=r["path"], label=label,
        ).model_dump())

    return success(data={
        "source_version": {"version_id": v.version_id, "version_no": v.version_no, "status": v.status},
        "nodes": nodes,
    })


@router.get("/edges")
def list_edges(db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """查询所有血缘边（视图 v_lineage_edge）"""
    result = db.execute(text("SELECT * FROM v_lineage_edge")).mappings().all()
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
