"""导入与质检接口"""
import csv
import hashlib
import io
import json
import re
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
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
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp")


def _bbox_keys(rule: QualityRule) -> list[str]:
    try:
        params = json.loads(rule.params or "{}")
    except (ValueError, RecursionError):
        return []
    keys = params.get("keys") if isinstance(params, dict) else None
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
    schema_fields = db.query(DatasetSchema).filter(DatasetSchema.dataset_id == dataset_id).all()
    allowed_labels = set()
    for s in schema_fields:
        if s.field_name == "label" and s.allowed_values:
            allowed_labels = set(s.allowed_values.split(","))

    checksum = hashlib.sha256(content).hexdigest()

    # 幂等保护：同一文件（校验和相同）重复上传直接返回业务错误，避免命中 uk_file_checksum 唯一约束导致 500
    duplicated = db.query(ImportFile).filter(ImportFile.checksum == checksum).first()
    if duplicated:
        raise HTTPException(
            status_code=409,
            detail=f"该文件已导入过（校验和重复），对应批次 batch_id={duplicated.batch_id}",
        )

    # 创建导入批次
    batch = ImportBatch(
        dataset_id=dataset_id, operator_id=user.user_id,
        status="checked", file_count=1, record_count=len(rows),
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

    # 行级质检
    issues = []
    seen_sample_nos = set()
    path_required = next((r for r in rules if r.rule_type == "required" and r.field_name == "image_path"), None)
    path_format = next((r for r in rules if r.rule_type == "format" and r.field_name == "image_path"), None)
    bbox_format = next((r for r in rules if r.rule_type == "format" and r.field_name == "bbox_json"), None)
    required_bbox_keys = _bbox_keys(bbox_format) if bbox_format else []
    for i, row in enumerate(rows):
        sample_no = row.get("sample_no", "").strip()
        label = row.get("label", "").strip()
        image_path = row.get("image_path", "").strip()
        bbox_str = row.get("bbox_json", "").strip()

        # required: sample_no
        if not sample_no:
            rule = next((r for r in rules if r.rule_type == "required" and r.field_name == "sample_no"), None)
            if rule:
                issues.append(QualityIssue(
                    version_id=None, rule_id=rule.rule_id, sample_no=sample_no,
                    severity=rule.severity, status="open",
                    detail=f"第{i+1}行: sample_no必填但为空"))

        # unique: sample_no
        if sample_no and sample_no in seen_sample_nos:
            rule = next((r for r in rules if r.rule_type == "unique" and r.field_name == "sample_no"), None)
            if rule:
                issues.append(QualityIssue(
                    version_id=None, rule_id=rule.rule_id, sample_no=sample_no,
                    severity=rule.severity, status="open",
                    detail=f"第{i+1}行: sample_no={sample_no}重复"))
        if sample_no:
            seen_sample_nos.add(sample_no)

        # required: label
        if not label:
            rule = next((r for r in rules if r.rule_type == "required" and r.field_name == "label"), None)
            if rule:
                issues.append(QualityIssue(
                    version_id=None, rule_id=rule.rule_id, sample_no=sample_no,
                    severity=rule.severity, status="open",
                    detail=f"第{i+1}行: label必填但为空"))

        # enum: label
        if label and allowed_labels and label not in allowed_labels:
            rule = next((r for r in rules if r.rule_type == "enum" and r.field_name == "label"), None)
            if rule:
                issues.append(QualityIssue(
                    version_id=None, rule_id=rule.rule_id, sample_no=sample_no,
                    severity=rule.severity, status="open",
                    detail=f"第{i+1}行: label={label}不在合法值列表中"))

        if not image_path and path_required:
            issues.append(QualityIssue(
                version_id=None, rule_id=path_required.rule_id, sample_no=sample_no,
                severity=path_required.severity, status="open",
                detail=f"第{i+1}行: image_path必填但为空"))
        elif image_path and path_format and not image_path.lower().endswith(IMAGE_SUFFIXES):
            issues.append(QualityIssue(
                version_id=None, rule_id=path_format.rule_id, sample_no=sample_no,
                severity=path_format.severity, status="open",
                detail=f"第{i+1}行: image_path 的文件后缀不是支持的图片格式"))

        if bbox_str and bbox_format:
            detail = _bbox_format_issue(bbox_str, required_bbox_keys)
            if detail:
                issues.append(QualityIssue(
                    version_id=None, rule_id=bbox_format.rule_id, sample_no=sample_no,
                    severity=bbox_format.severity, status="open",
                    detail=f"第{i+1}行: {detail}"))

    db.commit()

    result = PrecheckResult(
        valid=len(issues) == 0,
        total_rows=len(rows),
        issues=[QualityIssueOut.model_validate({
            "issue_id": 0, "version_id": 0, "rule_id": iss.rule_id,
            "sample_no": iss.sample_no, "severity": iss.severity,
            "status": iss.status, "detail": iss.detail,
            "repaired_in_version_id": None, "detected_at": datetime.now(),
        }) for iss in issues],
    )
    return success(data={
        "batch": ImportBatchOut.model_validate(batch).model_dump(),
        "precheck": result.model_dump(),
    })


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
    按 JSON_TABLE 展开行数据 → 去重 → 写入 sample_record，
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
    """对版本执行质检：规则匹配全部下沉到存储过程 sp_run_quality_check。

    过程内部幂等（先清空该版本 open 异常再重算），issue_open_count 由触发器同步。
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
        db.execute(text("CALL sp_run_quality_check(:v, :d)"),
                   {"v": version_id, "d": dataset_id})
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=_signal_message(e, "质检失败"))

    issues = db.query(QualityIssue).filter(
        QualityIssue.version_id == version_id, QualityIssue.status == "open"
    ).order_by(QualityIssue.issue_id).all()
    return success(data=[QualityIssueOut.model_validate(i).model_dump() for i in issues])
