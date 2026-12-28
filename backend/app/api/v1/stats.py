"""统计看板接口：直接读数据库视图与函数，按成员项目权限隔离过滤。"""
import csv
import io
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import allowed_project_ids, require_dataset_role, require_project_role, require_version_role
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.schemas.common import success

router = APIRouter(prefix="/stats", tags=["统计看板"])


def _exec_scoped(db: Session, sql: str, params: dict, expanding_keys: tuple[str, ...] = ()):
    stmt = text(sql)
    for k in expanding_keys:
        if k in params:
            stmt = stmt.bindparams(bindparam(k, expanding=True))
    return db.execute(stmt, params).mappings().all()


@router.get("/quality-dashboard")
def quality_dashboard(
    dataset_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """质检看板：视图 v_quality_dashboard（数据集 × 版本 的异常分布与异常率），按项目成员隔离。"""
    if dataset_id is not None:
        require_dataset_role(db, user, dataset_id, "viewer")
    pids = allowed_project_ids(db, user)
    if pids is not None and not pids:
        return success(data=[])

    sql = "SELECT qd.* FROM v_quality_dashboard qd JOIN dataset d ON d.dataset_id = qd.dataset_id WHERE 1 = 1"
    params: dict = {}
    if pids is not None:
        sql += " AND d.project_id IN :pids"
        params["pids"] = sorted(pids)
    if dataset_id:
        sql += " AND qd.dataset_id = :did"
        params["did"] = dataset_id
    sql += " ORDER BY qd.dataset_id, qd.version_id"
    rows = _exec_scoped(db, sql, params, ("pids",))
    return success(data=[dict(r) for r in rows])


@router.get("/metric-trend")
def metric_trend(
    project_id: int | None = None,
    metric_name: str | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """指标趋势：视图 v_version_metric_trend（窗口函数 LAG 计算上一版本差值），按项目成员隔离。"""
    if project_id is not None:
        require_project_role(db, user, project_id, "viewer")
    pids = allowed_project_ids(db, user)
    if pids is not None and not pids:
        return success(data=[])

    sql = """SELECT t.* FROM v_version_metric_trend t
               JOIN experiment e ON e.experiment_id = t.experiment_id
              WHERE 1 = 1"""
    params: dict = {}
    if pids is not None:
        sql += " AND e.project_id IN :pids"
        params["pids"] = sorted(pids)
    if project_id:
        sql += " AND e.project_id = :pid"
        params["pid"] = project_id
    if metric_name:
        sql += " AND t.metric_name = :mn"
        params["mn"] = metric_name
    sql += " ORDER BY t.metric_name, t.split, t.created_at"
    rows = _exec_scoped(db, sql, params, ("pids",))
    return success(data=[dict(r) for r in rows])


@router.get("/project-overview")
def project_overview(
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """项目概览：视图 v_project_overview（数据集/版本/实验/未解决异常汇总），按项目成员隔离。"""
    pids = allowed_project_ids(db, user)
    if pids is not None and not pids:
        return success(data=[])
    sql = "SELECT * FROM v_project_overview"
    params: dict = {}
    if pids is not None:
        sql += " WHERE project_id IN :pids"
        params["pids"] = sorted(pids)
    sql += " ORDER BY project_id"
    rows = _exec_scoped(db, sql, params, ("pids",))
    return success(data=[dict(r) for r in rows])


@router.get("/export")
def export_quality_dashboard(
    dataset_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """导出质检看板为 CSV（复用视图 v_quality_dashboard，按项目成员隔离）。"""
    if dataset_id is not None:
        require_dataset_role(db, user, dataset_id, "viewer")
    pids = allowed_project_ids(db, user)
    rows = []
    if pids is None or pids:
        sql = "SELECT qd.* FROM v_quality_dashboard qd JOIN dataset d ON d.dataset_id = qd.dataset_id WHERE 1 = 1"
        params: dict = {}
        if pids is not None:
            sql += " AND d.project_id IN :pids"
            params["pids"] = sorted(pids)
        if dataset_id:
            sql += " AND qd.dataset_id = :did"
            params["did"] = dataset_id
        sql += " ORDER BY qd.dataset_id, qd.version_id"
        rows = _exec_scoped(db, sql, params, ("pids",))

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
    require_version_role(db, user, version_id, "viewer")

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
    """质量分数趋势：视图 v_quality_score（当前值 + 历次体检记录），按项目成员隔离。"""
    if dataset_id is not None:
        require_dataset_role(db, user, dataset_id, "viewer")
    if version_id is not None:
        require_version_role(db, user, version_id, "viewer")
    pids = allowed_project_ids(db, user)
    if pids is not None and not pids:
        return success(data=[])

    sql = "SELECT qs.* FROM v_quality_score qs JOIN dataset d ON d.dataset_id = qs.dataset_id"
    params: dict = {}
    where: list[str] = []
    if pids is not None:
        where.append("d.project_id IN :pids")
        params["pids"] = sorted(pids)
    if dataset_id:
        where.append("qs.dataset_id = :did")
        params["did"] = dataset_id
    if version_id:
        where.append("qs.version_id = :vid")
        params["vid"] = version_id
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY qs.dataset_id, qs.version_id, qs.run_id"
    rows = _exec_scoped(db, sql, params, ("pids",))
    return success(data=[dict(r) for r in rows])


@router.get("/workbench")
def workbench(
    project_id: int | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """工作台统计：异常率排名 / 治理总分趋势 / 最近质检，按项目成员隔离。"""
    if project_id is not None:
        require_project_role(db, user, project_id, "viewer")
    pids = allowed_project_ids(db, user)
    if pids is not None and not pids:
        return success(data={"anomaly_ranking": [], "score_trend": [], "recent_runs": []})

    dash_sql = """
        SELECT d.project_id, qd.dataset_id, qd.dataset_name, qd.version_id, qd.version_no,
               qd.version_status, qd.sample_count,
               (qd.open_high + qd.open_medium + qd.open_low) AS open_count,
               qd.total_issues, qd.issue_rate_pct
          FROM v_quality_dashboard qd
          JOIN dataset d ON d.dataset_id = qd.dataset_id
         WHERE 1 = 1
    """
    params: dict = {}
    if pids is not None:
        dash_sql += " AND d.project_id IN :pids"
        params["pids"] = sorted(pids)
    if project_id:
        dash_sql += " AND d.project_id = :pid"
        params["pid"] = project_id
    dash_sql += " ORDER BY qd.issue_rate_pct DESC, open_count DESC"
    dash = _exec_scoped(db, dash_sql, params, ("pids",))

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

    score_sql = """
        SELECT d.dataset_id, d.name AS dataset_name, v.version_id, v.version_no,
               v.status AS version_status, COALESCE(v.quality_score, 100.00) AS current_score
          FROM dataset_version v
          JOIN dataset d ON d.dataset_id = v.dataset_id
         WHERE 1 = 1
    """
    score_params: dict = {}
    if pids is not None:
        score_sql += " AND d.project_id IN :pids"
        score_params["pids"] = sorted(pids)
    if project_id:
        score_sql += " AND d.project_id = :pid"
        score_params["pid"] = project_id
    score_sql += " ORDER BY v.version_id"
    score_rows = _exec_scoped(db, score_sql, score_params, ("pids",))
    score_trend = [
        {**dict(r), "current_score": float(r["current_score"]) if r["current_score"] is not None else None}
        for r in score_rows
    ]

    run_sql = """
        SELECT q.run_id, q.version_id, q.dataset_id, q.score, q.issue_count,
               q.sample_total, q.triggered_by, q.run_at
          FROM quality_check_run q
          JOIN dataset d ON d.dataset_id = q.dataset_id
         WHERE 1 = 1
    """
    run_params: dict = {}
    if pids is not None:
        run_sql += " AND d.project_id IN :pids"
        run_params["pids"] = sorted(pids)
    if project_id:
        run_sql += " AND d.project_id = :pid"
        run_params["pid"] = project_id
    run_sql += " ORDER BY q.run_at DESC LIMIT 20"
    run_rows = _exec_scoped(db, run_sql, run_params, ("pids",))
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
