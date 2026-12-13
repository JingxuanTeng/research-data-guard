"""统计看板接口：直接读数据库视图与函数，不在应用层做聚合"""
import csv
import io
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.schemas.common import success

router = APIRouter(prefix="/stats", tags=["统计看板"])


@router.get("/quality-dashboard")
def quality_dashboard(
    dataset_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """质检看板：视图 v_quality_dashboard（数据集 × 版本 的异常分布与异常率）"""
    sql = "SELECT * FROM v_quality_dashboard"
    params = {}
    if dataset_id:
        sql += " WHERE dataset_id = :did"
        params["did"] = dataset_id
    sql += " ORDER BY dataset_id, version_id"
    rows = db.execute(text(sql), params).mappings().all()
    return success(data=[dict(r) for r in rows])


@router.get("/metric-trend")
def metric_trend(
    project_id: int | None = None,
    metric_name: str | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """指标趋势：视图 v_version_metric_trend（窗口函数 LAG 计算上一版本差值）"""
    sql = """SELECT t.* FROM v_version_metric_trend t
               JOIN experiment e ON e.experiment_id = t.experiment_id
              WHERE 1 = 1"""
    params = {}
    if project_id:
        sql += " AND e.project_id = :pid"
        params["pid"] = project_id
    if metric_name:
        sql += " AND t.metric_name = :mn"
        params["mn"] = metric_name
    sql += " ORDER BY t.metric_name, t.split, t.created_at"
    rows = db.execute(text(sql), params).mappings().all()
    return success(data=[dict(r) for r in rows])


@router.get("/project-overview")
def project_overview(
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """项目概览：视图 v_project_overview（数据集/版本/实验/未解决异常汇总）"""
    rows = db.execute(text("SELECT * FROM v_project_overview ORDER BY project_id")).mappings().all()
    return success(data=[dict(r) for r in rows])


@router.get("/export")
def export_quality_dashboard(
    dataset_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """导出质检看板为 CSV（复用视图 v_quality_dashboard）。"""
    sql = "SELECT * FROM v_quality_dashboard"
    params = {}
    if dataset_id:
        sql += " WHERE dataset_id = :did"
        params["did"] = dataset_id
    sql += " ORDER BY dataset_id, version_id"
    rows = db.execute(text(sql), params).mappings().all()

    columns = ["dataset_id", "dataset_name", "version_id", "version_no", "version_status",
               "sample_count", "open_high", "open_medium", "open_low",
               "repaired_count", "waived_count", "total_issues", "issue_rate_pct"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    for r in rows:
        writer.writerow([r.get(c) for c in columns])

    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="quality-dashboard.csv"'},
    )


@router.get("/versions/{version_id}/issue-rate")
def version_issue_rate(
    version_id: int,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """版本异常率：调用数据库函数 fn_issue_rate 与 fn_version_root"""
    exists = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail="版本不存在")

    row = db.execute(text("""
        SELECT :vid AS version_id,
               fn_issue_rate(:vid)  AS issue_rate_pct,
               fn_version_root(:vid) AS root_version_id
    """), {"vid": version_id}).mappings().first()
    data = dict(row)
    data["version_no"] = exists.version_no
    data["sample_count"] = exists.sample_count
    data["issue_open_count"] = exists.issue_open_count
    return success(data=data)
