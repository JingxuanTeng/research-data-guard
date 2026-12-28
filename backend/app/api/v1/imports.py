"""导入与质检接口"""
import csv
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_dataset_role
from app.models.sys_user import SysUser
from app.models.dataset import Dataset, DatasetSchema
from app.models.quality_rule import QualityRule, QualityIssue
from app.models.dataset_version import DatasetVersion
from app.models.import_batch import ImportBatch, ImportFile
from app.schemas.quality import ImportBatchOut, QualityIssueOut, PrecheckResult
from app.schemas.common import success

router = APIRouter(prefix="/imports", tags=["导入与质检"])

EXPECTED_HEADERS = ["sample_no", "image_path", "label", "bbox_json"]
OPTIONAL_HEADERS = ["numeric_value"]
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp")


def _bbox_keys(rule: QualityRule) -> list[str]:
    """读取 bbox_json 格式规则的必填键；兼容 {"keys":[...]} 与 ["x","y","w","h"] 两种写法。"""
    try:
        params = json.loads(rule.params or "{}")
    except (ValueError, RecursionError):
        return []
    keys = params.get("keys") if isinstance(params, dict) else params
    if isinstance(keys, list) and all(isinstance(key, str) for key in keys):
        return keys
    return []


def _reject_json_constant(value: str):
    raise ValueError(f"无效的 JSON 常量: {value}")


def _bbox_format_issue(value: str, required_keys: list[str]) -> str | None:
    try:
        bbox = json.loads(value, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError):
        return "bbox_json 不是合法的 JSON"
    if not isinstance(bbox, dict):
        return "bbox_json 必须是 JSON 对象"
    missing_keys = [key for key in required_keys if key not in bbox]
    if missing_keys:
        return f"bbox_json 缺少字段：{', '.join(missing_keys)}"
    return None


def _signal_message(exc: Exception, fallback: str) -> str:
    """把存储过程 SIGNAL 的 MESSAGE_TEXT 抽出来，作为可读的业务错误返回。"""
    text_msg = str(exc)
    # pymysql: (pymysql.err.OperationalError) (1644, '该批次已导入过...')
    m = re.search(r"\((?:1644|45000),\s*'([^']+)'\)", text_msg)
    if m:
        return m.group(1).strip()
    return fallback


def _allowed_labels(db: Session, dataset_id: int) -> set[str]:
    allowed: set[str] = set()
    for s in db.query(DatasetSchema).filter(DatasetSchema.dataset_id == dataset_id).all():
        if s.field_name == "label" and s.allowed_values:
            allowed = set(s.allowed_values.split(","))
    return allowed


def _range_bounds(rule: QualityRule) -> tuple[Decimal | None, Decimal | None]:
    """解析 range 规则的 min/max 阈值（params: {"min":0,"max":1}）。"""
    try:
        params = json.loads(rule.params or "{}")
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(params, dict):
        return None, None
    bounds: list[Decimal | None] = []
    for key in ("min", "max"):
        raw = params.get(key)
        if raw is None or raw == "":
            bounds.append(None)
            continue
        try:
            d = Decimal(str(raw))
            bounds.append(d if d.is_finite() else None)
        except InvalidOperation:
            bounds.append(None)
    return bounds[0], bounds[1]


def _precheck_rows(rows: list[dict], rules: list[QualityRule], allowed_labels: set[str]) -> list[dict]:
    """按导入预检规则（对齐 sp_run_quality_check 的 8 类启用规则）重算预检异常，返回结构化明细。

    与版本级质检 sp_run_quality_check 分离：预检异常不落 quality_issue（version_id 非空约束），
    只存 import_batch.issue_count 冗余列；异常 CSV 下载时由本函数按 rows_json 重算。
    """
    active_rules = [r for r in rules if r.enabled is None or int(r.enabled) != 0]

    def find_rule(rule_type: str, field_name: str) -> QualityRule | None:
        return next((r for r in active_rules if r.rule_type == rule_type and r.field_name == field_name), None)

    path_format_rule = find_rule("format", "image_path")
    bbox_format_rule = find_rule("format", "bbox_json") or find_rule("json_format", "bbox_json")
    required_bbox_keys = _bbox_keys(bbox_format_rule) if bbox_format_rule else []
    range_rules = [(r, *_range_bounds(r)) for r in active_rules if r.rule_type == "range"]
    ref_rule = find_rule("referential_integrity", "label")
    imbalance_rule = find_rule("class_imbalance", "label")

    label_counts: Counter[str] = Counter()
    total_labeled = 0
    imbalance_threshold = Decimal("5")
    if imbalance_rule:
        raw_threshold = (imbalance_rule.threshold or "").strip()
        if raw_threshold:
            try:
                parsed_th = Decimal(raw_threshold)
                if parsed_th.is_finite():
                    imbalance_threshold = parsed_th
            except InvalidOperation:
                pass
        for row in rows:
            lbl = (row.get("label") or "").strip()
            if lbl:
                label_counts[lbl] += 1
                total_labeled += 1

    issues: list[dict] = []
    seen: set[str] = set()
    for i, row in enumerate(rows):
        line = i + 1
        sample_no = (row.get("sample_no") or "").strip()
        image_path = (row.get("image_path") or "").strip()
        label = (row.get("label") or "").strip()
        bbox_str = (row.get("bbox_json") or "").strip()

        rule = find_rule("required", "sample_no")
        if not sample_no and rule:
            issues.append({"line": line, "field": "sample_no", "reason": "sample_no必填但为空",
                           "raw_value": "", "sample_no": "", "rule_id": rule.rule_id, "severity": rule.severity})

        if sample_no and sample_no in seen:
            rule = find_rule("unique", "sample_no")
            if rule:
                issues.append({"line": line, "field": "sample_no", "reason": f"sample_no={sample_no}重复",
                               "raw_value": sample_no, "sample_no": sample_no, "rule_id": rule.rule_id, "severity": rule.severity})
        if sample_no:
            seen.add(sample_no)

        rule = find_rule("required", "label")
        if not label and rule:
            issues.append({"line": line, "field": "label", "reason": "label必填但为空",
                           "raw_value": "", "sample_no": sample_no, "rule_id": rule.rule_id, "severity": rule.severity})

        rule = find_rule("enum", "label")
        if label and allowed_labels and label not in allowed_labels and rule:
            issues.append({"line": line, "field": "label", "reason": f"label={label}不在合法值列表中",
                           "raw_value": label, "sample_no": sample_no, "rule_id": rule.rule_id, "severity": rule.severity})

        if label and allowed_labels and label not in allowed_labels and ref_rule:
            issues.append({"line": line, "field": "label", "reason": f"label={label} 在标签字典中不存在（引用完整性）",
                           "raw_value": label, "sample_no": sample_no, "rule_id": ref_rule.rule_id, "severity": ref_rule.severity})

        if label and imbalance_rule and total_labeled > 0:
            pct = (Decimal(label_counts[label]) * Decimal(100)) / Decimal(total_labeled)
            if pct < imbalance_threshold:
                issues.append({
                    "line": line, "field": "label",
                    "reason": f"label={label} 占比 {pct:.2f}% 低于阈值 {imbalance_threshold:.2f}%",
                    "raw_value": label, "sample_no": sample_no,
                    "rule_id": imbalance_rule.rule_id, "severity": imbalance_rule.severity,
                })

        rule = find_rule("required", "image_path")
        if not image_path and rule:
            issues.append({"line": line, "field": "image_path", "reason": "image_path必填但为空",
                           "raw_value": "", "sample_no": sample_no, "rule_id": rule.rule_id, "severity": rule.severity})
        elif image_path and path_format_rule and not image_path.lower().endswith(IMAGE_SUFFIXES):
            issues.append({"line": line, "field": "image_path", "reason": "image_path 的文件后缀不是支持的图片格式",
                           "raw_value": image_path, "sample_no": sample_no,
                           "rule_id": path_format_rule.rule_id, "severity": path_format_rule.severity})

        if bbox_str and bbox_format_rule:
            detail = _bbox_format_issue(bbox_str, required_bbox_keys)
            if detail:
                issues.append({"line": line, "field": "bbox_json", "reason": detail,
                               "raw_value": bbox_str, "sample_no": sample_no,
                               "rule_id": bbox_format_rule.rule_id, "severity": bbox_format_rule.severity})

        for r_rule, min_v, max_v in range_rules:
            raw_num = (row.get(r_rule.field_name) or "").strip()
            if not raw_num:
                continue
            try:
                num_val = Decimal(raw_num)
                if not num_val.is_finite():
                    raise InvalidOperation
            except InvalidOperation:
                issues.append({
                    "line": line, "field": r_rule.field_name,
                    "reason": f"{r_rule.field_name}={raw_num} 不是合法数值",
                    "raw_value": raw_num, "sample_no": sample_no,
                    "rule_id": r_rule.rule_id, "severity": r_rule.severity,
                })
                continue
            if (min_v is not None and num_val < min_v) or (max_v is not None and num_val > max_v):
                issues.append({
                    "line": line, "field": r_rule.field_name,
                    "reason": f"{r_rule.field_name}={raw_num} 超出阈值 {r_rule.params}",
                    "raw_value": raw_num, "sample_no": sample_no,
                    "rule_id": r_rule.rule_id, "severity": r_rule.severity,
                })

    return issues


@router.post("/{dataset_id}/upload")
async def upload_csv(
    dataset_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    content = await file.read()
    try:
        csv_text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="CSV 文件须使用 UTF-8 编码") from exc

    # 结构级校验：严格解析 CSV，提前拦截列数不一致/引号格式错误（numeric_value 为可选数值列）
    reader = csv.DictReader(io.StringIO(csv_text, newline=""), strict=True)
    try:
        headers = reader.fieldnames or []
        if set(EXPECTED_HEADERS) - set(headers):
            raise HTTPException(
                status_code=422,
                detail=f"表头不匹配，期望: {EXPECTED_HEADERS}，实际: {headers}",
            )

        rows = []
        for row_no, row in enumerate(reader, start=1):
            if None in row or None in row.values():
                raise HTTPException(status_code=422, detail=f"第 {row_no} 条数据的列数与表头不一致")
            rows.append(row)
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="CSV 格式错误，请检查引号和分隔符") from exc

    dataset = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="数据集不存在")
    # 写操作需要 editor 及以上角色
    require_dataset_role(db, user, dataset_id, "editor")

    rules = db.query(QualityRule).filter(QualityRule.dataset_id == dataset_id).all()
    allowed_labels = _allowed_labels(db, dataset_id)

    checksum = hashlib.sha256(content).hexdigest()

    # 幂等保护：同一文件（校验和相同）重复上传直接返回业务错误，避免命中 uk_file_checksum 唯一约束导致 500
    duplicated = db.query(ImportFile).filter(ImportFile.checksum == checksum).first()
    if duplicated:
        raise HTTPException(
            status_code=409,
            detail=f"该文件已导入过（校验和重复），对应批次 batch_id={duplicated.batch_id}",
        )

    precheck_issues = _precheck_rows(rows, rules, allowed_labels)

    # 创建导入批次（issue_count 落盘预检异常数）
    batch = ImportBatch(
        dataset_id=dataset_id, operator_id=user.user_id,
        status="checked", file_count=1, record_count=len(rows),
        issue_count=len(precheck_issues),
    )
    db.add(batch)
    db.flush()

    import_file = ImportFile(
        batch_id=batch.batch_id, filename=file.filename,
        checksum=checksum, row_count=len(rows), is_valid=1,
        # 原始文本与解析后的行一并入库，后续建版本由存储过程在数据库侧展开
        content=csv_text, rows_json=json.dumps(rows, ensure_ascii=False),
    )
    db.add(import_file)
    db.commit()

    result = PrecheckResult(
        valid=len(precheck_issues) == 0,
        total_rows=len(rows),
        issues=[QualityIssueOut.model_validate({
            "issue_id": 0, "version_id": 0, "rule_id": d["rule_id"] or 0,
            "sample_no": d["sample_no"], "severity": d["severity"],
            "status": "open", "detail": f"第{d['line']}行: {d['reason']}",
            "repaired_in_version_id": None, "detected_at": datetime.now(),
        }) for d in precheck_issues],
    )
    return success(data={
        "batch": ImportBatchOut.model_validate(batch).model_dump(),
        "precheck": result.model_dump(),
    })


@router.get("/{dataset_id}/batches")
def list_batches(
    dataset_id: int,
    status: str | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """批次追踪：按数据集查导入批次，附操作人脱敏名，可按 status 过滤。"""
    require_dataset_role(db, user, dataset_id, "viewer")
    q = (
        db.query(ImportBatch, SysUser.display_name)
        .join(SysUser, SysUser.user_id == ImportBatch.operator_id)
        .filter(ImportBatch.dataset_id == dataset_id)
    )
    if status:
        q = q.filter(ImportBatch.status == status)
    rows = q.order_by(ImportBatch.created_at.desc()).all()
    return success(data=[{
        "batch_id": b.batch_id,
        "dataset_id": b.dataset_id,
        "status": b.status,
        "file_count": b.file_count,
        "record_count": b.record_count,
        "issue_count": b.issue_count,
        "operator_id": b.operator_id,
        "operator_name": operator_name,
        "error_msg": b.error_msg,
        "created_at": str(b.created_at),
    } for b, operator_name in rows])


@router.get("/{dataset_id}/batches/{batch_id}/issues-export")
def export_batch_issues(
    dataset_id: int,
    batch_id: int,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """按 rows_json 重算预检异常并导出 CSV（带 UTF-8 BOM，含 行号/字段/原因/原始值）。"""
    require_dataset_role(db, user, dataset_id, "viewer")
    batch = db.query(ImportBatch).filter(ImportBatch.batch_id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="导入批次不存在")
    if batch.dataset_id != dataset_id:
        raise HTTPException(status_code=400, detail="批次不属于该数据集")

    file_row = db.query(ImportFile).filter(ImportFile.batch_id == batch_id).first()
    rows: list[dict] = json.loads(file_row.rows_json) if (file_row and file_row.rows_json) else []
    rules = db.query(QualityRule).filter(QualityRule.dataset_id == dataset_id).all()
    allowed_labels = _allowed_labels(db, dataset_id)
    issues = _precheck_rows(rows, rules, allowed_labels)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["行号", "字段", "原因", "原始值"])
    for d in issues:
        writer.writerow([d["line"], d["field"], d["reason"], d["raw_value"]])

    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content.encode("utf-8"),
        # 仅声明 text/csv：Starlette 会按 charset 自动补 "; charset=utf-8"（写死会重复两遍）
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="batch-{batch_id}-issues.csv"'},
    )


@router.post("/{dataset_id}/create-version")
def create_version_from_batch(
    dataset_id: int,
    batch_id: int,
    version_no: str,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """从导入批次创建 draft 版本。

    解析与入库全部下沉到存储过程 sp_create_version_from_batch：
    按 JSON_TABLE 展开行数据（含 numeric_value）→ 去重 → 写入 sample_record，
    版本号冲突/批次已导入/内容为空 由过程内 SIGNAL 拦截。
    """
    batch = db.query(ImportBatch).filter(ImportBatch.batch_id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="导入批次不存在")
    if batch.dataset_id != dataset_id:
        raise HTTPException(status_code=400, detail="批次不属于该数据集")
    require_dataset_role(db, user, dataset_id, "editor")

    try:
        result = db.execute(text("CALL sp_create_version_from_batch(:b, :no, :op)"), {
            "b": batch_id, "no": version_no, "op": user.user_id,
        })
        row = result.mappings().first()
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=_signal_message(e, "创建版本失败"))

    return success(data=dict(row) if row else {"version_no": version_no})


@router.post("/{dataset_id}/quality-check/{version_id}")
def run_quality_check(
    dataset_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """对版本执行质检：八类规则匹配下沉到存储过程 sp_run_quality_check（3 参）。

    过程内部幂等（先清空该版本 open 异常再重算），评分口径由 fn_quality_score 唯一决定，
    运行记录写入 quality_check_run，触发器回写 dataset_version.quality_score。
    """
    version = db.query(DatasetVersion).filter(DatasetVersion.version_id == version_id).first()
    if not version:
        raise HTTPException(status_code=404, detail="版本不存在")
    if version.dataset_id != dataset_id:
        raise HTTPException(status_code=404, detail="该数据集下不存在此版本")
    require_dataset_role(db, user, dataset_id, "editor")

    if version.status != "draft":
        raise HTTPException(status_code=409, detail="仅草稿版本可重新执行质检")

    try:
        result = db.execute(
            text("CALL sp_run_quality_check(:v, :d, :t)"),
            {"v": version_id, "d": dataset_id, "t": "manual"},
        )
        row = result.mappings().first()
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=_signal_message(e, "质检失败"))

    issues = db.query(QualityIssue).filter(
        QualityIssue.version_id == version_id, QualityIssue.status == "open"
    ).order_by(QualityIssue.severity.desc(), QualityIssue.issue_id).all()

    return success(data={
        "score": float(row["score"]) if row and row["score"] is not None else None,
        "run_id": row["run_id"] if row else None,
        "issues": [QualityIssueOut.model_validate(i).model_dump() for i in issues],
    })
