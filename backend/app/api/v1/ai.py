"""AI 只读分析接口（Text-to-SQL 与版本质量诊断）"""
import datetime
import json
import re
from decimal import Decimal
import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core import vector_service
from app.core.config import settings
from app.core.database import get_db, get_readonly_db
from app.core.deps import get_current_user
from app.core.permissions import require_project_role, require_version_role
from app.models.project import ProjectMember
from app.models.sys_user import SysUser
from app.schemas.ai import QualityReportRequest, SqlExecuteRequest, TextToSqlRequest
from app.schemas.common import success

router = APIRouter(prefix="/ai", tags=["AI分析"])

SCHEMA_CONTEXT = """
可用只读视图与字段（MySQL 8+）：
1. v_sample_overview(project_id, project_name, dataset_id, dataset_name, version_id, version_no, version_status, sample_id, sample_no, image_path, label, bbox_json, is_valid)
2. v_quality_summary(project_id, dataset_id, dataset_name, version_id, version_no, version_status, rule_id, rule_name, rule_type, severity, issue_status, issue_count)
3. v_version_overview(project_id, version_id, dataset_id, dataset_name, version_no, status, sample_count, issue_open_count, published_at, parent_version_id, experiment_count, open_issue_count)
4. v_experiment_overview(experiment_id, project_id, project_name, experiment_name, experiment_status, version_id, version_no, creator_name, metric_name, split, metric_value, created_at)
5. v_experiment_compare(exp_a_id, exp_b_id, metric_name, split, value_a, value_b, diff, pct_change)
6. v_lineage_edge(from_type, from_id, to_type, to_id, relation)
7. v_repair_overview(project_id, dataset_id, dataset_name, repair_id, from_version_id, to_version_id, from_version_no, to_version_no, issue_id, sample_no, severity, issue_status, operator_id, operator_name, repair_detail, created_at)
8. v_impact_sample(project_id, dataset_id, dataset_name, sample_no, version_id, version_no, version_status, experiment_id, experiment_name, issue_id, severity, issue_status, repair_id, repaired_to_version_id)
9. v_quality_score(dataset_id, dataset_name, version_id, version_no, version_status, current_score, run_id, score, sample_total, distinct_issue_samples, issue_count, rule_breakdown, triggered_by, run_at)
10. quality_check_run(run_id, version_id, dataset_id, score, sample_total, distinct_issue_samples, issue_count, rule_breakdown, triggered_by, run_at)
11. experiment_version(experiment_id, version_id, purpose)
12. experiment_config(experiment_id, hyperparams, random_seed, environment, code_version, created_at)
13. repair_record(repair_id, from_version_id, to_version_id, issue_id, operator_id, repair_detail, created_at)
14. sample_record_hist(hist_id, sample_id, version_id, repair_id, field_name, old_value, new_value, changed_at)
15. quality_issue(issue_id, version_id, rule_id, sample_no, severity, status, detail, repaired_in_version_id, detected_at)
""".strip()

PROJECT_SCOPED_VIEWS = {
    "v_sample_overview",
    "v_quality_summary",
    "v_version_overview",
    "v_experiment_overview",
    "v_repair_overview",
    "v_impact_sample",
}

FORBIDDEN_KEYWORDS_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|GRANT|REVOKE|"
    r"CALL|EXEC|EXECUTE|SET|SHOW|USE|LOCK|UNLOCK|HANDLER|LOAD|"
    r"INTO\s+OUTFILE|INTO\s+DUMPFILE|LOAD_FILE|SLEEP|BENCHMARK)\b",
    re.IGNORECASE,
)
FORBIDDEN_TABLES_RE = re.compile(
    r"(\bsys_user\b|\bproject_member\b|\binformation_schema\b|\bperformance_schema\b|\bmysql\b|\bsys\s*\.)",
    re.IGNORECASE,
)
UNSAFE_QUESTION_RE = re.compile(
    r"(sys_user|password|密码|删库|删除|清空|篡改|drop\s+table|delete\s+from|update\s+\w+\s+set|insert\s+into)",
    re.IGNORECASE,
)
STRING_LITERAL_RE = re.compile(r"'(?:''|\\'|[^'])*'|\"(?:\"\"|\\\"|[^\"])*\"")


def _strip_string_literals(sql: str) -> str:
    return STRING_LITERAL_RE.sub("''", sql)


def _serialize_value(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime.datetime, datetime.date)):
        return val.isoformat(sep=" ")
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return val


def validate_readonly_sql(raw_sql: str) -> str:
    """校验 SQL 必须为单条只读 SELECT/WITH 查询，并规范化 LIMIT 行数上限"""
    sql = raw_sql.strip().rstrip(";").strip()
    if not sql:
        raise HTTPException(status_code=400, detail="安全拦截：SQL 不能为空")

    unquoted = _strip_string_literals(sql)
    if ";" in unquoted:
        raise HTTPException(status_code=400, detail="安全拦截：禁止多语句拼接执行")
    if "--" in unquoted or "/*" in unquoted or "*/" in unquoted or "#" in unquoted:
        raise HTTPException(status_code=400, detail="安全拦截：只读查询不允许包含 SQL 注释符")
    if not re.match(r"^(SELECT|WITH)\b", unquoted, re.IGNORECASE):
        raise HTTPException(status_code=400, detail="安全拦截：仅允许 SELECT 或 WITH 只读查询")
    if FORBIDDEN_KEYWORDS_RE.search(unquoted):
        raise HTTPException(status_code=400, detail="安全拦截：检测到禁止的写操作或系统指令关键字")
    if FORBIDDEN_TABLES_RE.search(unquoted):
        raise HTTPException(status_code=400, detail="安全拦截：禁止访问系统表或用户凭证表")

    m_offset = re.search(r"\bLIMIT\s+(\d+)\s+OFFSET\s+(\d+)\s*$", sql, re.IGNORECASE)
    m_comma = re.search(r"\bLIMIT\s+(\d+)\s*,\s*(\d+)\s*$", sql, re.IGNORECASE)
    m_simple = re.search(r"\bLIMIT\s+(\d+)\s*$", sql, re.IGNORECASE)

    if m_offset:
        cnt = min(int(m_offset.group(1)), 200)
        off = int(m_offset.group(2))
        sql = re.sub(r"\bLIMIT\s+\d+\s+OFFSET\s+\d+\s*$", f"LIMIT {cnt} OFFSET {off}", sql, flags=re.IGNORECASE)
    elif m_comma:
        off = int(m_comma.group(1))
        cnt = min(int(m_comma.group(2)), 200)
        sql = re.sub(r"\bLIMIT\s+\d+\s*,\s*\d+\s*$", f"LIMIT {off}, {cnt}", sql, flags=re.IGNORECASE)
    elif m_simple:
        cnt = min(int(m_simple.group(1)), 200)
        sql = re.sub(r"\bLIMIT\s+\d+\s*$", f"LIMIT {cnt}", sql, flags=re.IGNORECASE)
    else:
        sql = f"{sql} LIMIT 100"
    return sql


def _is_sql_scoped_to_project(sql: str, project_id: int) -> bool:
    """校验非管理员的 AI 生成 SQL 仅访问含 project_id 的安全视图且未用 OR 绕过项目隔离"""
    unquoted = _strip_string_literals(sql)
    refs = re.findall(r"\b(?:FROM|JOIN)\s+`?([a-zA-Z0-9_]+)`?", unquoted, re.IGNORECASE)
    if not refs or not all(r.lower() in PROJECT_SCOPED_VIEWS for r in refs):
        return False
    if re.search(r"\bUNION\b|\bOR\b", unquoted, re.IGNORECASE):
        return False
    if not re.search(rf"\bproject_id\s*=\s*{int(project_id)}\b", unquoted, re.IGNORECASE):
        return False
    other_pids = re.findall(r"\bproject_id\s*=\s*(\d+)\b", unquoted, re.IGNORECASE)
    if any(int(p) != int(project_id) for p in other_pids):
        return False
    return True


def _execute_readonly(ro_db: Session, sql: str) -> tuple[list[str], list[dict]]:
    safe_sql = validate_readonly_sql(sql)
    try:
        res = ro_db.execute(text(safe_sql))
        columns = list(res.keys())
        rows = [
            {col: _serialize_value(val) for col, val in zip(columns, row)}
            for row in res.fetchall()
        ]
        return columns, rows
    except DBAPIError as e:
        raise HTTPException(status_code=400, detail="只读查询失败，请检查查询字段和访问权限") from e


def _fallback_sql(question: str, project_id: int | None) -> tuple[str, str]:
    if UNSAFE_QUESTION_RE.search(question):
        raise HTTPException(status_code=400, detail="安全拦截：AI 分析仅支持只读统计查询，禁止写操作或访问敏感凭证")

    proj_where = f"WHERE project_id = {int(project_id)} " if project_id is not None else ""
    q = question.lower()

    # 最近七天谁修复最多（走脱敏视图 v_repair_overview，屏蔽密码）
    if ("最近七天" in q or "最近7天" in q) and ("修复" in q or "repair" in q):
        conds = []
        if project_id is not None:
            conds.append(f"project_id = {int(project_id)}")
        conds.append("created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)")
        where = "WHERE " + " AND ".join(conds)
        sql = (
            "SELECT operator_name, COUNT(*) AS repair_count "
            f"FROM v_repair_overview {where} "
            "GROUP BY operator_name ORDER BY repair_count DESC LIMIT 10"
        )
        return sql, "统计最近七天各成员修复异常的数量排名"

    # 哪些数据集长期未质检（近七天无 quality_check_run）
    if any(k in q for k in ("长期未质检", "未质检", "没质检", "多久没质检", "没有质检")):
        where = f"WHERE d.project_id = {int(project_id)} " if project_id is not None else ""
        sql = (
            "SELECT d.dataset_id, d.name AS dataset_name, MAX(q.run_at) AS last_check_at "
            "FROM dataset d LEFT JOIN quality_check_run q ON q.dataset_id = d.dataset_id "
            f"{where}"
            "GROUP BY d.dataset_id, d.name "
            "HAVING MAX(q.run_at) IS NULL OR MAX(q.run_at) < DATE_SUB(NOW(), INTERVAL 7 DAY) "
            "ORDER BY last_check_at LIMIT 20"
        )
        return sql, "找出最近七天没有质检运行记录的数据集"

    if any(k in q for k in ("标签", "类别", "分布", "样本", "label", "sample")):
        sql = (
            "SELECT version_no, version_status, COALESCE(label, '(缺失)') AS label, COUNT(*) AS sample_count "
            f"FROM v_sample_overview {proj_where}"
            "GROUP BY version_no, version_status, label "
            "ORDER BY version_no, sample_count DESC LIMIT 100"
        )
        return sql, "统计各版本下样本标签分布情况"

    if any(k in q for k in ("异常", "质检", "问题", "issue", "规则", "缺失")):
        sql = (
            "SELECT version_no, rule_name, rule_type, severity, issue_status, issue_count "
            f"FROM v_quality_summary {proj_where}"
            "ORDER BY version_no, issue_count DESC LIMIT 100"
        )
        return sql, "汇总各版本质检规则命中与异常处置状态"

    if any(k in q for k in ("对比", "compare", "提升", "diff")):
        if project_id is not None:
            sql = (
                "SELECT c.exp_a_id, c.exp_b_id, c.metric_name, c.split, c.value_a, c.value_b, c.diff, c.pct_change "
                "FROM v_experiment_compare c "
                "JOIN experiment ea ON ea.experiment_id = c.exp_a_id "
                "JOIN experiment eb ON eb.experiment_id = c.exp_b_id "
                f"WHERE ea.project_id = {int(project_id)} AND eb.project_id = {int(project_id)} "
                "ORDER BY c.metric_name, c.split LIMIT 100"
            )
        else:
            sql = (
                "SELECT exp_a_id, exp_b_id, metric_name, split, value_a, value_b, diff, pct_change "
                "FROM v_experiment_compare "
                "ORDER BY metric_name, split LIMIT 100"
            )
        return sql, "查询实验间同名指标的对比差值与变化幅度"

    if any(k in q for k in ("实验", "指标", "map", "precision", "recall", "experiment")):
        sql = (
            "SELECT experiment_name, version_no, creator_name, metric_name, split, metric_value "
            f"FROM v_experiment_overview {proj_where}"
            "ORDER BY experiment_id, metric_name, split LIMIT 100"
        )
        return sql, "查询实验及其关联版本、评测指标明细"

    if any(k in q for k in ("修复", "变更", "历史", "repair")):
        if project_id is not None:
            sql = (
                "SELECT r.repair_id, r.from_version_id, r.to_version_id, r.issue_id, "
                "h.field_name, h.old_value, h.new_value, r.repair_detail, r.created_at "
                "FROM repair_record r "
                "JOIN dataset_version v ON v.version_id = r.from_version_id "
                "JOIN dataset d ON d.dataset_id = v.dataset_id "
                "LEFT JOIN sample_record_hist h ON h.repair_id = r.repair_id "
                f"WHERE d.project_id = {int(project_id)} "
                "ORDER BY r.repair_id DESC LIMIT 100"
            )
        else:
            sql = (
                "SELECT r.repair_id, r.from_version_id, r.to_version_id, r.issue_id, "
                "h.field_name, h.old_value, h.new_value, r.repair_detail, r.created_at "
                "FROM repair_record r "
                "LEFT JOIN sample_record_hist h ON h.repair_id = r.repair_id "
                "ORDER BY r.repair_id DESC LIMIT 100"
            )
        return sql, "追溯数据修复记录与样本字段前后值变化"

    sql = (
        "SELECT version_id, dataset_name, version_no, status, sample_count, open_issue_count, experiment_count, published_at "
        f"FROM v_version_overview {proj_where}"
        "ORDER BY version_id LIMIT 100"
    )
    return sql, "查询数据集各版本样本数、未解决异常数与实验关联概览"


def _infer_chart(columns: list[str], rows: list[dict]) -> dict:
    """根据查询结果列/行，推导前端可渲染的图表元信息（x 维度 + y 度量 + 类型）。"""
    if not rows:
        return {"type": "table", "x": None, "y": None}

    numeric_cols: list[str] = []
    for c in columns:
        sample = [r.get(c) for r in rows if r.get(c) is not None]
        if sample and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in sample):
            numeric_cols.append(c)

    x = next((c for c in columns if c not in numeric_cols), columns[0])
    y = next((c for c in numeric_cols if c != x), (numeric_cols[0] if numeric_cols else None))

    if x is None or y is None:
        return {"type": "table", "x": x, "y": y}

    chart_type = "bar"
    x_vals = [r.get(x) for r in rows if r.get(x) is not None]
    y_vals = [r.get(y) for r in rows if r.get(y) is not None]

    # 时间维度 → 折线
    if x_vals and all(isinstance(v, str) for v in x_vals) and all("-" in v or ":" in v for v in x_vals):
        chart_type = "line"
    # 单类别 + 占比/百分比 → 饼图
    elif len(numeric_cols) == 1 and len(rows) <= 20 and y_vals:
        total = sum(float(v) for v in y_vals)
        if 0.9 <= total <= 1.1 or 99.0 <= total <= 101.0:
            chart_type = "pie"
    return {"type": chart_type, "x": x, "y": y}


def _conclude(question: str, columns: list[str], rows: list[dict], use_fallback_only: bool) -> dict:
    """基于查询结果生成 AI 结论（无 Key 时降级为规则化一句话总结）。"""
    if not use_fallback_only and settings.DEEPSEEK_API_KEY:
        try:
            parsed = _call_deepseek_json(
                "你是科研数据治理助手。严格基于传入的查询结果撰写一句话结论，不要编造数字。"
                '返回 JSON：{"summary": "一句话结论", "suggestions": ["最多2条建议"]}。',
                json.dumps({"question": question, "columns": columns,
                            "rows": rows[:50], "row_count": len(rows)}, ensure_ascii=False),
            )
            summary = str(parsed.get("summary") or "").strip()
            suggestions = [str(x).strip() for x in (parsed.get("suggestions") or []) if str(x).strip()][:2]
            if summary:
                return {"mode": "deepseek", "summary": summary, "suggestions": suggestions}
        except Exception:
            pass

    summary = f"查询共返回 {len(rows)} 行结果。"
    suggestions: list[str] = []
    if rows and any(r.get("repair_count") is not None for r in rows):
        top = max(rows, key=lambda r: r.get("repair_count") or 0)
        summary = f"最近修复最多的是 {top.get('operator_name')}，共 {top.get('repair_count')} 次。"
    elif rows and any(r.get("issue_count") is not None for r in rows):
        summary = f"共检索到 {len(rows)} 条质检异常相关记录。"
    return {"mode": "fallback", "summary": summary, "suggestions": suggestions}


def _call_deepseek_json(system_prompt: str, user_prompt: str) -> dict:
    if not settings.DEEPSEEK_API_KEY:
        raise RuntimeError("DEEPSEEK_API_KEY 未配置")

    base = settings.DEEPSEEK_BASE_URL.rstrip("/")
    url = f"{base}/chat/completions"
    payload = {
        "model": settings.DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=20.0) as client:
        resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    content = data["choices"][0]["message"]["content"]
    return json.loads(content)


def _generate_sql_via_deepseek(question: str, project_id: int | None, strict_views: bool = False) -> tuple[str, str]:
    scope_hint = ""
    if project_id is not None:
        scope_hint = f"必须在 WHERE 条件中强制加上 project_id = {int(project_id)}。"
        if strict_views:
            scope_hint += " 且只允许从 v_sample_overview、v_quality_summary、v_version_overview、v_experiment_overview 这 4 个含 project_id 的视图中查询，不要使用 UNION 或 OR。"

    sys_prompt = (
        "你是 MySQL 数据分析助手。只能基于给定的只读视图与业务表生成单条只读 SELECT 查询，禁止写操作、禁止访问 sys_user。"
        "如果用户请求删除、修改、插入数据或读取用户密码表，必须拒绝并返回 "
        '{"refused": true, "sql": "", "explanation": "拒绝原因"}。'
        "正常请求严格返回 JSON："
        '{"refused": false, "sql": "SELECT ...", "explanation": "一句话说明查询逻辑"}。\n\n'
        f"{SCHEMA_CONTEXT}\n{scope_hint}"
    )
    parsed = _call_deepseek_json(sys_prompt, f"用户问题：{question}")
    if parsed.get("refused"):
        raise HTTPException(status_code=400, detail=f"安全拦截：{parsed.get('explanation') or '拒绝非只读或敏感查询'}")
    sql = str(parsed.get("sql") or "").strip()
    explanation = str(parsed.get("explanation") or "AI 生成只读查询").strip()
    if not sql:
        raise ValueError("LLM 未返回有效 SQL")
    return sql, explanation


@router.post("/text-to-sql")
def text_to_sql(
    req: TextToSqlRequest,
    db: Session = Depends(get_db),
    ro_db: Session = Depends(get_readonly_db),
    user: SysUser = Depends(get_current_user),
):
    scoped_project_id = req.project_id
    if user.role == "admin":
        if scoped_project_id is not None:
            require_project_role(db, user, scoped_project_id, "viewer")
    else:
        if scoped_project_id is not None:
            require_project_role(db, user, scoped_project_id, "viewer")
        else:
            member = db.query(ProjectMember).filter(ProjectMember.user_id == user.user_id).first()
            if not member:
                raise HTTPException(status_code=403, detail="当前账号未加入任何项目，无权执行数据分析")
            scoped_project_id = member.project_id

    if UNSAFE_QUESTION_RE.search(req.question):
        raise HTTPException(status_code=400, detail="安全拦截：AI 分析仅支持只读查询，禁止写操作或访问敏感表")

    mode = "deepseek"
    fallback_reason = None
    if req.use_fallback_only or not settings.DEEPSEEK_API_KEY:
        mode = "fallback"
        sql, explanation = _fallback_sql(req.question, scoped_project_id)
    else:
        try:
            sql, explanation = _generate_sql_via_deepseek(
                req.question, scoped_project_id, strict_views=(user.role != "admin")
            )
            sql = validate_readonly_sql(sql)
            if user.role != "admin" and not _is_sql_scoped_to_project(sql, scoped_project_id):
                mode = "fallback"
                fallback_reason = "模型生成 SQL 未严格限定当前项目范围，已自动切换受控项目只读查询"
                sql, explanation = _fallback_sql(req.question, scoped_project_id)
        except HTTPException:
            raise
        except Exception as exc:
            mode = "fallback"
            fallback_reason = "模型服务暂不可用，已切换到本地统计查询"
            sql, explanation = _fallback_sql(req.question, scoped_project_id)

    safe_sql = validate_readonly_sql(sql)
    columns, rows = _execute_readonly(ro_db, safe_sql)
    chart = _infer_chart(columns, rows)
    conclusion = _conclude(req.question, columns, rows, use_fallback_only=(mode == "fallback"))
    return success(data={
        "question": req.question,
        "project_id": scoped_project_id,
        "mode": mode,
        "fallback_reason": fallback_reason,
        "sql": safe_sql,
        "explanation": explanation,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "chart": chart,
        "conclusion": conclusion,
    })


@router.post("/execute-readonly")
def execute_readonly_sql(
    req: SqlExecuteRequest,
    ro_db: Session = Depends(get_readonly_db),
    user: SysUser = Depends(get_current_user),
):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="仅系统管理员可直接执行自定义只读 SQL")
    safe_sql = validate_readonly_sql(req.sql)
    columns, rows = _execute_readonly(ro_db, safe_sql)
    return success(data={
        "sql": safe_sql,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
    })


@router.post("/quality-report")
def generate_quality_report(
    req: QualityReportRequest,
    db: Session = Depends(get_db),
    ro_db: Session = Depends(get_readonly_db),
    user: SysUser = Depends(get_current_user),
):
    require_version_role(db, user, req.version_id, "viewer")

    ver_row = ro_db.execute(
        text("SELECT * FROM v_version_overview WHERE version_id = :vid"),
        {"vid": req.version_id},
    ).mappings().first()
    if not ver_row:
        raise HTTPException(status_code=404, detail="版本不存在")

    label_rows = ro_db.execute(
        text(
            "SELECT COALESCE(label, '(缺失)') AS label, COUNT(*) AS cnt "
            "FROM v_sample_overview WHERE version_id = :vid "
            "GROUP BY label ORDER BY cnt DESC"
        ),
        {"vid": req.version_id},
    ).mappings().all()

    issue_rows = ro_db.execute(
        text(
            "SELECT rule_name, severity, issue_status, issue_count "
            "FROM v_quality_summary WHERE version_id = :vid "
            "ORDER BY issue_count DESC"
        ),
        {"vid": req.version_id},
    ).mappings().all()

    unstructured_facts: dict = {
        "images": 0,
        "texts": 0,
        "open_count": 0,
        "image_open": 0,
        "text_open": 0,
        "top_issues": [],
    }
    try:
        did = int(ver_row["dataset_id"])
        u_data = vector_service.list_unstructured_issues(did)
        u_sum = u_data.get("summary") or {}
        u_open_items = [it for it in (u_data.get("items") or []) if it.get("status") == "open"]
        unstructured_facts = {
            "images": int(u_sum.get("images", 0)),
            "texts": int(u_sum.get("texts", 0)),
            "open_count": int(u_sum.get("open_count", 0)),
            "image_open": int(u_sum.get("image_open", 0)),
            "text_open": int(u_sum.get("text_open", 0)),
            "top_issues": [
                {
                    "modality": it.get("modality"),
                    "sample_no": it.get("sample_no"),
                    "code": it.get("code"),
                    "rule_label": it.get("rule_label"),
                    "severity": it.get("severity"),
                    "detail": it.get("detail"),
                }
                for it in u_open_items[:8]
            ],
        }
    except Exception:  # noqa: BLE001 向量库异常不阻塞结构化质量报告
        pass

    facts = {
        "version": {k: _serialize_value(v) for k, v in dict(ver_row).items()},
        "label_distribution": [{k: _serialize_value(v) for k, v in dict(r).items()} for r in label_rows],
        "quality_issues": [{k: _serialize_value(v) for k, v in dict(r).items()} for r in issue_rows],
        "unstructured": unstructured_facts,
    }

    mode = "deepseek"
    summary_text = ""
    recommendations: list[str] = []

    if not req.use_fallback_only and settings.DEEPSEEK_API_KEY:
        try:
            parsed = _call_deepseek_json(
                "你是科研多模态数据集质量治理工程师。严格基于传入的结构化数据库事实（version/label_distribution/quality_issues）"
                "与非结构化图像/文本向量库事实（unstructured），撰写简明诊断，不要编造任何不存在的数字或样本。返回 JSON："
                '{"summary": "2-4句客观现状总结，同时涵盖结构化与图像/文本情况", "recommendations": ["最多4条具体可执行建议"]}。',
                json.dumps(facts, ensure_ascii=False),
            )
            summary_text = str(parsed.get("summary") or "").strip()
            recs = parsed.get("recommendations")
            if isinstance(recs, list):
                recommendations = [str(x).strip() for x in recs if str(x).strip()][:4]
        except Exception:
            mode = "fallback"

    if not summary_text:
        mode = "fallback"
        v = facts["version"]
        open_cnt = int(v.get("open_issue_count") or 0)
        sample_cnt = int(v.get("sample_count") or 0)
        exp_cnt = int(v.get("experiment_count") or 0)
        u = facts["unstructured"]
        u_open = int(u.get("open_count") or 0)
        readiness = "已满足结构化发布门禁" if open_cnt == 0 else f"尚有 {open_cnt} 条结构化未解决异常阻塞发布"
        u_part = (
            f"；非结构化向量库含 {u['images']} 张图像与 {u['texts']} 条文本，"
            + (f"检出 {u_open} 条待处理告警（图像 {u['image_open']}、文本 {u['text_open']}）。" if u_open > 0 else "暂未检出待处理告警。")
            if (u["images"] + u["texts"]) > 0
            else "。"
        )
        summary_text = (
            f"版本 {v.get('version_no')} 当前状态为 {v.get('status')}，共包含 {sample_cnt} 条结构化样本，"
            f"关联实验 {exp_cnt} 个，{readiness}{u_part}"
        )
        if open_cnt > 0:
            recommendations.append("优先修复或审核豁免结构化 open 异常，使未解决计数归零后再发布不可篡改版本。")
        else:
            recommendations.append("结构化快照无未解决异常，可安全引用其作为实验基线或对照数据集。")
        if any(item["label"] == "(缺失)" for item in facts["label_distribution"]):
            recommendations.append("检测到存在空标签样本，建议通过修复流程补齐标签并生成新版本快照。")

        u_codes = {it.get("code") for it in u.get("top_issues") or []}
        if "pii_leak" in u_codes:
            recommendations.append("文本语料存在手机号/邮箱/证件号等敏感 PII 隐私泄露，建议在异常明细中点击「一键脱敏」立即清洗。")
        if "bbox_out_of_bounds" in u_codes:
            recommendations.append("图像样本存在标注框超出画幅越界告警，建议点击「修正框 → 一键自动裁剪至画幅内」修复。")
        if "near_duplicate" in u_codes or "exact" in u_codes:
            recommendations.append("向量库检出高相似度视觉/语义近重复样本，建议在「样本与向量」对比核验或删除冗余副本，避免训练数据泄露。")
        if any(c in u_codes for c in ("too_dark", "blurry_image", "low_contrast")):
            recommendations.append("部分图像存在过暗、低对比度或模糊失焦告警，建议人工复核后剔除低质帧或由审核员登记豁免理由。")
        recommendations = recommendations[:4]

    return success(data={
        "mode": mode,
        "facts": facts,
        "summary": summary_text,
        "recommendations": recommendations,
    })
