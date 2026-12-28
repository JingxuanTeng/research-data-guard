"""向量数据库（ChromaDB）与非结构化图像/文本样本接口。"""
from __future__ import annotations

import json
import mimetypes
import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import vector_service
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import allowed_dataset_ids, require_dataset_role
from app.models.audit_log import AuditLog
from app.models.dataset import Dataset
from app.models.dataset_version import DatasetVersion
from app.models.sample_record import SampleRecord
from app.models.sys_user import SysUser
from app.schemas.common import success

router = APIRouter(prefix="/vectors", tags=["向量数据库与非结构化样本"])

VALID_MODALITIES = {"all", "image", "text", "structured"}
MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_TEXT_BYTES = 5 * 1024 * 1024  # 5 MB
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class TextAssetCreate(BaseModel):
    title: str = Field("", max_length=200)
    label: str = Field("", max_length=64)
    sample_no: str = Field("", max_length=64)
    filename: str = Field("", max_length=200)
    content: str = Field(..., max_length=500000)


class VectorSearchReq(BaseModel):
    query_text: str = Field("", max_length=1000)
    similar_to_asset_id: str = Field("", max_length=128)
    modality: str = Field("all")
    top_k: int = Field(8, ge=1, le=30)


class SyncStructuredReq(BaseModel):
    version_id: int


class AssetRepairReq(BaseModel):
    bbox: dict | None = None
    auto_clamp_bbox: bool = False
    content: str | None = Field(None, max_length=500000)
    redact_pii: bool = False
    title: str | None = Field(None, max_length=200)
    label: str | None = Field(None, max_length=64)
    repair_note: str = Field("", max_length=300)


class AssetWaiveReq(BaseModel):
    code: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(..., min_length=1, max_length=300)


def _ensure_dataset_exists(db: Session, dataset_id: int) -> Dataset:
    ds = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="数据集不存在")
    return ds


def _validate_modality(modality: str) -> str:
    if modality not in VALID_MODALITIES:
        raise HTTPException(status_code=422, detail=f"非法模态类型，可选: {sorted(VALID_MODALITIES)}")
    return modality


def _record_vector_audit(db: Session, user: SysUser, dataset_id: int, action: str, detail: str) -> None:
    """将非结构化样本上传、修复、脱敏、豁免与删除统一写入 audit_log，实现全模态可追溯。"""
    db.add(
        AuditLog(
            operator_id=user.user_id,
            entity_type="vector_asset",
            entity_id=int(dataset_id),
            action=action[:32],
            detail=(detail or "")[:490],
        )
    )
    db.commit()


@router.get("/status")
def get_vector_status(user: SysUser = Depends(get_current_user)):
    """返回 ChromaDB 引擎状态、嵌入模式与各集合向量总数。"""
    return success(data=vector_service.get_status())


@router.get("/overview")
def get_vectors_overview(
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """按用户可见数据集汇总图像/文本/结构化向量规模与非结构化待处理告警（用于项目首页卡片）。"""
    allowed = allowed_dataset_ids(db, user)
    return success(data=vector_service.get_datasets_overview(dataset_ids=allowed))


@router.get("/datasets/{dataset_id}/assets")
def list_dataset_assets(
    dataset_id: int,
    modality: str = Query("all"),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "viewer")
    _validate_modality(modality)
    return success(data=vector_service.list_assets(dataset_id, modality=modality))


@router.post("/datasets/{dataset_id}/upload-image")
async def upload_image_asset(
    dataset_id: int,
    file: UploadFile = File(...),
    label: str = Form(""),
    caption: str = Form(""),
    sample_no: str = Form(""),
    bbox_json: str = Form(""),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")

    raw = await file.read()
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="图像文件过大，单张上限 15 MB")

    bbox: dict | None = None
    if bbox_json and bbox_json.strip():
        try:
            parsed = json.loads(bbox_json)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"bbox_json 不是合法 JSON：{exc}") from exc
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=422, detail="bbox_json 必须是包含 x/y/w/h 的 JSON 对象")
        bbox = parsed

    asset = vector_service.add_image_asset(
        dataset_id=dataset_id,
        raw_bytes=raw,
        filename=file.filename or "upload.png",
        label=label.strip(),
        caption=caption.strip(),
        sample_no=sample_no.strip(),
        bbox=bbox,
    )
    _record_vector_audit(
        db, user, dataset_id, "upload_image",
        f"上传图像 {asset['sample_no']}（{asset['width']}×{asset['height']}，状态={asset['quality_status']}，告警={len(asset['issues'])}条）",
    )
    return success(data=asset)


@router.post("/datasets/{dataset_id}/upload-text")
def upload_text_asset(
    dataset_id: int,
    req: TextAssetCreate,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")

    asset = vector_service.add_text_asset(
        dataset_id=dataset_id,
        content=req.content,
        title=req.title.strip(),
        filename=req.filename.strip(),
        label=req.label.strip(),
        sample_no=req.sample_no.strip(),
    )
    _record_vector_audit(
        db, user, dataset_id, "upload_text",
        f"录入文本 {asset['sample_no']}（{asset['title']}，状态={asset['quality_status']}，告警={len(asset['issues'])}条）",
    )
    return success(data=asset)


@router.post("/datasets/{dataset_id}/upload-text-file")
async def upload_text_file_asset(
    dataset_id: int,
    file: UploadFile = File(...),
    title: str = Form(""),
    label: str = Form(""),
    sample_no: str = Form(""),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")

    raw = await file.read()
    if len(raw) > MAX_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="文本文件过大，单个上限 5 MB")

    fname = file.filename or "document.txt"
    content = raw.decode("utf-8", errors="replace")
    asset = vector_service.add_text_asset(
        dataset_id=dataset_id,
        content=content,
        title=title.strip() or Path(fname).stem,
        filename=fname,
        label=label.strip(),
        sample_no=sample_no.strip(),
    )
    _record_vector_audit(
        db, user, dataset_id, "upload_text",
        f"上传文本文件 {asset['sample_no']}（{fname}，状态={asset['quality_status']}，告警={len(asset['issues'])}条）",
    )
    return success(data=asset)


@router.post("/datasets/{dataset_id}/seed-demo")
def seed_demo_assets(
    dataset_id: int,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """幂等加载 6 张演示道路图像 + 5 条中文科研文本（写入本地介质与 ChromaDB，不改动 MySQL 基线）。"""
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")
    return success(data=vector_service.seed_demo_unstructured(dataset_id))


@router.post("/datasets/{dataset_id}/sync-structured")
def sync_structured_version(
    dataset_id: int,
    req: SyncStructuredReq,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """将指定版本的 MySQL sample_record 同步索引到 ChromaDB，使结构化与非结构化统一语义检索。"""
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")
    ver = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.version_id == req.version_id, DatasetVersion.dataset_id == dataset_id)
        .first()
    )
    if not ver:
        raise HTTPException(status_code=404, detail="指定版本不存在或不属于当前数据集")

    rows = db.query(SampleRecord).filter(SampleRecord.version_id == ver.version_id).all()
    payload = [
        {
            "sample_no": s.sample_no,
            "image_path": s.image_path,
            "label": s.label,
            "bbox_json": s.bbox_json,
            "numeric_value": float(s.numeric_value) if s.numeric_value is not None else None,
            "is_valid": s.is_valid,
        }
        for s in rows
    ]
    return success(data=vector_service.sync_structured_samples(dataset_id, ver.version_id, payload))


@router.post("/datasets/{dataset_id}/search")
def search_dataset_vectors(
    dataset_id: int,
    req: VectorSearchReq,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "viewer")
    _validate_modality(req.modality)
    if not req.query_text.strip() and not req.similar_to_asset_id.strip():
        raise HTTPException(status_code=422, detail="请提供检索关键词（query_text）或参考样本（similar_to_asset_id）")
    return success(
        data=vector_service.search_vectors(
            dataset_id=dataset_id,
            query_text=req.query_text.strip(),
            similar_to_asset_id=req.similar_to_asset_id.strip(),
            modality=req.modality,
            top_k=req.top_k,
        )
    )


@router.get("/datasets/{dataset_id}/duplicates")
def detect_near_duplicates(
    dataset_id: int,
    threshold: float = Query(0.70, ge=0.3, le=1.0),
    modality: str = Query("all"),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "viewer")
    _validate_modality(modality)
    return success(
        data=vector_service.find_near_duplicates(
            dataset_id=dataset_id,
            threshold=threshold,
            modality=modality,
        )
    )


@router.get("/datasets/{dataset_id}/outliers")
def detect_outliers(
    dataset_id: int,
    modality: str = Query("all"),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "viewer")
    _validate_modality(modality)
    return success(data=vector_service.find_outliers(dataset_id=dataset_id, modality=modality))


@router.get("/datasets/{dataset_id}/issues")
def list_dataset_unstructured_issues(
    dataset_id: int,
    include_duplicates: bool = Query(True),
    threshold: float = Query(0.70, ge=0.3, le=1.0),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """返回指定数据集下图像/文本的非结构化质检异常、近重复告警与已修复/已豁免记录（打通质检体检明细）。"""
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "viewer")
    return success(
        data=vector_service.list_unstructured_issues(
            dataset_id=dataset_id,
            include_duplicates=include_duplicates,
            threshold=threshold,
        )
    )


@router.post("/datasets/{dataset_id}/assets/{asset_id}/repair")
def repair_dataset_asset(
    dataset_id: int,
    asset_id: str,
    req: AssetRepairReq,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """在线修复非结构化样本（修正越界标注框 / 一键 PII 脱敏 / 编辑文本内容）并重算向量与质检状态。"""
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")
    updated = vector_service.repair_asset(
        dataset_id=dataset_id,
        asset_id=asset_id,
        bbox=req.bbox,
        auto_clamp_bbox=req.auto_clamp_bbox,
        content=req.content,
        redact_pii=req.redact_pii,
        title=req.title,
        label=req.label,
        repair_note=req.repair_note.strip(),
    )
    if not updated:
        raise HTTPException(status_code=404, detail="指定非结构化样本不存在")
    mode_desc = "一键PII脱敏" if req.redact_pii else ("自动裁剪标注框" if req.auto_clamp_bbox else "人工编辑修正")
    _record_vector_audit(
        db, user, dataset_id, "repair",
        f"修复非结构化样本 {updated['sample_no']}（{mode_desc}，复检状态={updated['quality_status']}）",
    )
    return success(data=updated)


@router.post("/datasets/{dataset_id}/assets/{asset_id}/waive")
def waive_dataset_asset_issue(
    dataset_id: int,
    asset_id: str,
    req: AssetWaiveReq,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """豁免非结构化异常告警（需审核员及以上权限，持久化写入 ChromaDB 元数据）。"""
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "reviewer")
    updated = vector_service.waive_asset_issue(
        dataset_id=dataset_id,
        asset_id=asset_id,
        code=req.code,
        reason=req.reason,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="指定非结构化样本不存在")
    _record_vector_audit(
        db, user, dataset_id, "waive",
        f"豁免非结构化样本 {updated['sample_no']} 告警[{req.code}]：{req.reason}",
    )
    return success(data=updated)


@router.delete("/datasets/{dataset_id}/assets/{asset_id}")
def delete_dataset_asset(
    dataset_id: int,
    asset_id: str,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "editor")
    ok = vector_service.delete_asset(dataset_id, asset_id)
    if not ok:
        raise HTTPException(status_code=404, detail="指定样本资产不存在")
    _record_vector_audit(
        db, user, dataset_id, "delete",
        f"从 ChromaDB 删除非结构化样本 {asset_id}",
    )
    return success(data={"deleted": True, "asset_id": asset_id})


@router.get("/datasets/{dataset_id}/media/{filename}")
def get_media_file(
    dataset_id: int,
    filename: str,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """返回指定数据集下的原图文件（严格防目录穿越）。"""
    _ensure_dataset_exists(db, dataset_id)
    require_dataset_role(db, user, dataset_id, "viewer")
    if not _SAFE_FILENAME_RE.fullmatch(filename):
        raise HTTPException(status_code=400, detail="非法文件名")
    base = vector_service.media_dir(dataset_id).resolve()
    target = (base / filename).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(status_code=404, detail="媒体文件不存在")
    media_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(path=str(target), media_type=media_type or "application/octet-stream")
