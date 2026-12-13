"""血缘追踪接口（递归CTE，答辩高潮）"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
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
