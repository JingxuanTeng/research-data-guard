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
        # 仅声明 text/csv：Starlette 会按 charset 自动补 "; charset=utf-8"（写死会重复两遍）
        media_type="text/csv",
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


@router.get("/quality-score")
def quality_score(
    dataset_id: int | None = None,
    version_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """质量分数趋势：视图 v_quality_score（当前值 + 历次体检记录）。"""
    sql = "SELECT * FROM v_quality_score"
    params = {}
    where: list[str] = []
    if dataset_id:
        where.append("dataset_id = :did")
        params["did"] = dataset_id
    if version_id:
        where.append("version_id = :vid")
        params["vid"] = version_id
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY dataset_id, version_id, run_id"
    rows = db.execute(text(sql), params).mappings().all()
    return success(data=[dict(r) for r in rows])


@router.get("/workbench")
def workbench(
    project_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """工作台统计：异常率排名 / 治理总分趋势 / 最近质检。"""
    # 1. 异常率排名（v_quality_dashboard）
    dash_sql = """
        SELECT d.project_id, qd.dataset_id, qd.dataset_name, qd.version_id, qd.version_no,
               qd.version_status, qd.sample_count,
               (qd.open_high + qd.open_medium + qd.open_low) AS open_count,
               qd.total_issues, qd.issue_rate_pct
          FROM v_quality_dashboard qd
          JOIN dataset d ON d.dataset_id = qd.dataset_id
    """
    params = {}
    if project_id:
        dash_sql += " WHERE d.project_id = :pid"
        params["pid"] = project_id
    dash_sql += " ORDER BY qd.issue_rate_pct DESC, open_count DESC"
    dash = db.execute(text(dash_sql), params).mappings().all()

    anomaly_ranking: list[dict] = []
    for r in dash:
        if int(r["open_count"] or 0) > 0:
            anomaly_ranking.append({
                "dataset_name": r["dataset_name"],
                "version_id": r["version_id"],
                "version_no": r["version_no"],
                "open_count": int(r["open_count"] or 0),
                "issue_rate_pct": float(r["issue_rate_pct"]) if r["issue_rate_pct"] is not None else 0.0,
            })

    # 2. 治理总分趋势（每版本当前分，dataset_version.quality_score）
    score_sql = """
        SELECT d.dataset_id, d.name AS dataset_name, v.version_id, v.version_no,
               v.status AS version_status, COALESCE(v.quality_score, 100.00) AS current_score
          FROM dataset_version v
          JOIN dataset d ON d.dataset_id = v.dataset_id
    """
    score_params = {}
    if project_id:
        score_sql += " WHERE d.project_id = :pid"
        score_params["pid"] = project_id
    score_sql += " ORDER BY v.version_id"
    score_rows = db.execute(text(score_sql), score_params).mappings().all()
    score_trend = [
        {**dict(r), "current_score": float(r["current_score"]) if r["current_score"] is not None else None}
        for r in score_rows
    ]

    # 3. 最近质检（quality_check_run 最新 20 条）
    run_sql = """
        SELECT q.run_id, q.version_id, q.dataset_id, q.score, q.issue_count,
               q.sample_total, q.triggered_by, q.run_at
          FROM quality_check_run q
    """
    run_params = {}
    if project_id:
        run_sql = """
            SELECT q.run_id, q.version_id, q.dataset_id, q.score, q.issue_count,
                   q.sample_total, q.triggered_by, q.run_at
              FROM quality_check_run q
              JOIN dataset d ON d.dataset_id = q.dataset_id
             WHERE d.project_id = :pid
        """
        run_params["pid"] = project_id
    run_sql += " ORDER BY q.run_at DESC LIMIT 20"
    run_rows = db.execute(text(run_sql), run_params).mappings().all()
    recent_runs = [
        {**dict(r), "score": float(r["score"]) if r["score"] is not None else None,
         "run_at": str(r["run_at"])}
        for r in run_rows
    ]

    return success(data={
        "anomaly_ranking": anomaly_ranking,
        "score_trend": score_trend,
        "recent_runs": recent_runs,
    })
