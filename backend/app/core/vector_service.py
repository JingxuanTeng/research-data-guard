"""ChromaDB 本地持久化向量库 + 图像/文本非结构化质检与多模态向量化服务。

架构定位（双库协同 / Polyglot Persistence）：
- MySQL 8：强一致性事务、RBAC 权限、版本快照、防篡改触发器与审计日志；
- ChromaDB（PersistentClient）：持久化存储图像/文本/结构化样本的 256 维余弦向量与元数据，
  提供自然语言语义检索、以图搜相似、语义/视觉近重复去重与离群异常检测。
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import chromadb
import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, UnidentifiedImageError

from app.core.config import settings

ROOT_DIR = Path(__file__).resolve().parents[3]
EMBED_DIM = 256
IMAGE_COLLECTION = "rdg_image_samples"
TEXT_COLLECTION = "rdg_text_samples"

_client_lock = threading.Lock()
_chroma_client: chromadb.PersistentClient | None = None

# 常见科研/驾驶场景概念词簇（增强轻量本地向量在中文/英文跨词检索下的召回）
_CONCEPT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("car", "轿车", "小汽车", "汽车", "车辆", "机动车", "主干道", "道路"),
    ("pedestrian", "行人", "路人", "过街", "人行道", "路口"),
    ("bicycle", "自行车", "骑行", "单车", "非机动车", "骑行者"),
    ("truck", "卡车", "货车", "大车", "重型车", "遮挡"),
    ("cone", "锥桶", "雪糕筒", "路障", "施工", "警示"),
    ("night", "夜间", "暗光", "弱光", "黑夜", "夜晚", "低照度", "过暗"),
    ("day", "晴天", "白天", "晴朗", "日间", "光线良好"),
    ("rain", "雨天", "雾", "雨雾", "模糊", "失焦"),
    ("pii", "手机", "手机号", "电话", "邮箱", "身份证", "隐私", "敏感", "泄露"),
    ("issue", "异常", "越界", "缺失", "错误", "重复", "损坏", "误报", "标注"),
)

_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IDCARD_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def chroma_dir() -> Path:
    p = Path(settings.CHROMA_DIR)
    if not p.is_absolute():
        p = ROOT_DIR / p
    p.mkdir(parents=True, exist_ok=True)
    return p


def media_dir(dataset_id: int | None = None) -> Path:
    p = Path(settings.MEDIA_DIR)
    if not p.is_absolute():
        p = ROOT_DIR / p
    if dataset_id is not None:
        p = p / f"ds_{int(dataset_id)}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_chroma_client() -> chromadb.PersistentClient:
    global _chroma_client
    with _client_lock:
        if _chroma_client is None:
            _chroma_client = chromadb.PersistentClient(path=str(chroma_dir()))
        return _chroma_client


def _get_collection(name: str):
    client = get_chroma_client()
    return client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})


def embedding_mode() -> str:
    if (
        (settings.EMBEDDING_API_URL or "").strip()
        and (settings.EMBEDDING_API_KEY or "").strip()
        and (settings.EMBEDDING_MODEL or "").strip()
    ):
        return "external_api"
    return "local_multimodal"


def _l2_normalize(vec: np.ndarray) -> list[float]:
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-12 or not math.isfinite(norm):
        out = np.zeros(EMBED_DIM, dtype=np.float32)
        out[0] = 1.0
        return out.tolist()
    return (vec / norm).astype(np.float32).tolist()


def _hash_bucket(key: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest[:4], "little")
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    return val % dim, sign


def _project_text_local(text: str, dim: int = EMBED_DIM) -> np.ndarray:
    """多尺度中英文 N-gram（亚线性 TF）+ 概念词簇哈希投影，离线毫秒级产出语义向量。"""
    vec = np.zeros(dim, dtype=np.float32)
    cleaned = re.sub(r"\s+", " ", (text or "").strip().lower())
    if not cleaned:
        vec[0] = 1.0
        return vec

    counts: dict[str, float] = {}
    compact = re.sub(r"[^\w\u4e00-\u9fff]+", "", cleaned)
    # 1) 字符级 2-gram / 3-gram（对中文改写与近重复高度敏感）
    for n, weight in ((2, 1.15), (3, 1.35)):
        if len(compact) >= n:
            for i in range(len(compact) - n + 1):
                key = f"ng{n}:{compact[i : i + n]}"
                counts[key] = counts.get(key, 0.0) + weight

    # 2) 词元 unigram
    for tok in _TOKEN_RE.findall(cleaned):
        key = f"tok:{tok}"
        counts[key] = counts.get(key, 0.0) + 1.0

    for key, tf in counts.items():
        idx, sign = _hash_bucket(key, dim)
        vec[idx] += sign * (1.0 + math.log1p(tf))

    # 3) 领域概念词簇增强（让“夜间行人”与“弱光路口路人”在向量空间靠近）
    concept_vec = np.zeros(dim, dtype=np.float32)
    for c_idx, synonyms in enumerate(_CONCEPT_GROUPS):
        if any(word in cleaned for word in synonyms):
            for k in range(3):
                idx, sign = _hash_bucket(f"concept:{c_idx}:{k}", dim)
                concept_vec[idx] += sign

    v_norm = float(np.linalg.norm(vec))
    if v_norm > 1e-12:
        vec /= v_norm
    c_norm = float(np.linalg.norm(concept_vec))
    if c_norm > 1e-12:
        vec = vec * 0.78 + (concept_vec / c_norm) * 0.62

    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-12 else vec


def _embed_text_external(text: str) -> list[float] | None:
    if embedding_mode() != "external_api":
        return None
    try:
        url = settings.EMBEDDING_API_URL.rstrip("/")
        if not url.endswith("/embeddings"):
            url = f"{url}/embeddings"
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {settings.EMBEDDING_API_KEY}",
                "Content-Type": "application/json",
            },
            json={"model": settings.EMBEDDING_MODEL, "input": (text or "")[:4000]},
            timeout=12.0,
        )
        resp.raise_for_status()
        raw = resp.json()["data"][0]["embedding"]
        arr = np.asarray(raw, dtype=np.float32)
        if arr.size == EMBED_DIM:
            return _l2_normalize(arr)
        # 折叠投影到固定 256 维，保证与本地索引同维度可共存
        folded = np.zeros(EMBED_DIM, dtype=np.float32)
        for i, v in enumerate(arr):
            folded[i % EMBED_DIM] += float(v)
        return _l2_normalize(folded)
    except Exception:  # noqa: BLE001 外部接口异常自动回退本地特征引擎
        return None


def embed_text(text: str) -> list[float]:
    ext = _embed_text_external(text)
    if ext is not None:
        return ext
    return _l2_normalize(_project_text_local(text, EMBED_DIM))


def embed_image(img: Image.Image, caption: str = "") -> list[float]:
    """256 维图像多模态向量：128 维空间色彩/亮度 + 64 维边缘纹理梯度 + 64 维语义描述投影。"""
    rgb = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
    arr = np.asarray(rgb, dtype=np.float32) / 255.0

    # A) 128 维：4x4 网格 RGB 均值 + 全局 RGB 直方图（共 48 + 48 + 32 = 128）
    grid_feats: list[float] = []
    for r in range(4):
        for c in range(4):
            patch = arr[r * 16 : (r + 1) * 16, c * 16 : (c + 1) * 16]
            grid_feats.extend(patch.mean(axis=(0, 1)).tolist())  # 16 * 3 = 48
    hist_feats: list[float] = []
    for ch in range(3):
        h, _ = np.histogram(arr[:, :, ch], bins=16, range=(0.0, 1.0))
        hist_feats.extend((h / max(1, h.sum())).tolist())  # 3 * 16 = 48
    hsv = np.asarray(rgb.convert("HSV"), dtype=np.float32) / 255.0
    h_hist, _ = np.histogram(hsv[:, :, 0], bins=16, range=(0.0, 1.0))
    v_hist, _ = np.histogram(hsv[:, :, 2], bins=16, range=(0.0, 1.0))
    hsv_feats = (h_hist / max(1, h_hist.sum())).tolist() + (v_hist / max(1, v_hist.sum())).tolist()  # 32
    def _center_unit(vals: list[float]) -> np.ndarray:
        a = np.asarray(vals, dtype=np.float32)
        a = a - float(a.mean())
        n = float(np.linalg.norm(a))
        return a / n if n > 1e-12 else a

    color_vec = np.concatenate([
        _center_unit(grid_feats) * 0.55,
        _center_unit(hist_feats) * 0.55,
        _center_unit(hsv_feats) * 0.62,
    ])  # 128
    c_norm = float(np.linalg.norm(color_vec))
    if c_norm > 1e-12:
        color_vec /= c_norm

    # B) 64 维：4x4 块灰度均值、标准差、水平/垂直梯度能量（16 * 4 = 64）
    gray = np.asarray(rgb.convert("L"), dtype=np.float32) / 255.0
    gx = np.abs(np.diff(gray, axis=1, append=gray[:, -1:]))
    gy = np.abs(np.diff(gray, axis=0, append=gray[-1:, :]))
    tex_m, tex_s, tex_gx, tex_gy = [], [], [], []
    for r in range(4):
        for c in range(4):
            gp = gray[r * 16 : (r + 1) * 16, c * 16 : (c + 1) * 16]
            gxp = gx[r * 16 : (r + 1) * 16, c * 16 : (c + 1) * 16]
            gyp = gy[r * 16 : (r + 1) * 16, c * 16 : (c + 1) * 16]
            tex_m.append(float(gp.mean()))
            tex_s.append(float(gp.std()))
            tex_gx.append(float(gxp.mean()))
            tex_gy.append(float(gyp.mean()))
    tex_vec = np.concatenate([
        _center_unit(tex_m),
        _center_unit(tex_s),
        _center_unit(tex_gx),
        _center_unit(tex_gy),
    ])  # 64
    t_norm = float(np.linalg.norm(tex_vec))
    if t_norm > 1e-12:
        tex_vec /= t_norm

    # C) 64 维：标签/描述语义向量（赋能“以文搜图”与同类聚合）
    sem_vec = _project_text_local(caption, 64) if caption.strip() else np.zeros(64, dtype=np.float32)

    combined = np.concatenate([color_vec * 0.65, tex_vec * 0.45, sem_vec * 0.55])
    return _l2_normalize(combined)


def _image_to_thumb_data_url(img: Image.Image, max_size: tuple[int, int] = (320, 220)) -> str:
    copy = img.convert("RGB").copy()
    copy.thumbnail(max_size, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copy.save(buf, format="JPEG", quality=82)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def inspect_image_bytes(raw: bytes, filename: str, bbox: dict | None = None) -> dict[str, Any]:
    """对真实图像字节执行自动化非结构化质检：完整性/分辨率/明暗对比度/模糊度/标注框越界。"""
    sha = hashlib.sha256(raw).hexdigest()
    issues: list[dict[str, str]] = []
    if not raw:
        return {
            "sha256": sha,
            "valid_image": False,
            "width": 0,
            "height": 0,
            "brightness": 0.0,
            "contrast": 0.0,
            "sharpness": 0.0,
            "quality_status": "error",
            "issues": [{"code": "empty_file", "severity": "high", "message": "图像文件为空（0 字节）"}],
            "image": None,
        }
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return {
            "sha256": sha,
            "valid_image": False,
            "width": 0,
            "height": 0,
            "brightness": 0.0,
            "contrast": 0.0,
            "sharpness": 0.0,
            "quality_status": "error",
            "issues": [{"code": "corrupted_image", "severity": "high", "message": f"图像损坏或无法解码：{str(exc)[:80]}"}],
            "image": None,
        }

    w, h = img.size
    if w < 128 or h < 128:
        issues.append({"code": "low_resolution", "severity": "medium", "message": f"分辨率过低（{w}×{h} < 128×128）"})
    ratio = max(w / max(h, 1), h / max(w, 1))
    if ratio > 5.0:
        issues.append({"code": "extreme_aspect", "severity": "low", "message": f"宽高比异常（{ratio:.1f}:1）"})

    gray = np.asarray(img.convert("L"), dtype=np.float32)
    brightness = float(gray.mean())
    contrast = float(gray.std())
    if brightness < 32.0:
        issues.append({"code": "too_dark", "severity": "medium", "message": f"图像过暗（平均亮度 {brightness:.1f} < 32）"})
    elif brightness > 242.0:
        issues.append({"code": "overexposed", "severity": "medium", "message": f"图像过曝（平均亮度 {brightness:.1f} > 242）"})
    if contrast < 10.0:
        issues.append({"code": "low_contrast", "severity": "medium", "message": f"画面近纯色/对比度过低（std={contrast:.1f}）"})

    # 离散拉普拉斯方差估计清晰度（归一化到 160x120 消除尺寸差异）
    small_gray = np.asarray(img.convert("L").resize((160, 120), Image.Resampling.BILINEAR), dtype=np.float32)
    lap = (
        small_gray[:-2, 1:-1]
        + small_gray[2:, 1:-1]
        + small_gray[1:-1, :-2]
        + small_gray[1:-1, 2:]
        - 4.0 * small_gray[1:-1, 1:-1]
    )
    sharpness = float(lap.var())
    if sharpness < 18.0:
        issues.append({"code": "blurry_image", "severity": "medium", "message": f"图像模糊/失焦（清晰度 {sharpness:.1f} < 18）"})

    if isinstance(bbox, dict) and all(k in bbox for k in ("x", "y", "w", "h")):
        try:
            bx, by, bw, bh = float(bbox["x"]), float(bbox["y"]), float(bbox["w"]), float(bbox["h"])
            if bx < 0 or by < 0 or bw <= 0 or bh <= 0 or (bx + bw) > w or (by + bh) > h:
                issues.append({
                    "code": "bbox_out_of_bounds",
                    "severity": "high",
                    "message": f"标注框 ({int(bx)},{int(by)},{int(bw)}×{int(bh)}) 超出图像尺寸 {w}×{h}",
                })
        except (TypeError, ValueError):
            issues.append({"code": "bbox_invalid", "severity": "medium", "message": "标注框坐标非有效数值"})

    status = "ok"
    if any(i["severity"] == "high" for i in issues):
        status = "error"
    elif issues:
        status = "warning"

    return {
        "sha256": sha,
        "valid_image": True,
        "width": w,
        "height": h,
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "sharpness": round(sharpness, 2),
        "quality_status": status,
        "issues": issues,
        "image": img,
    }


def inspect_text_content(content: str, filename: str = "") -> dict[str, Any]:
    """对文本/语料执行自动化非结构化质检：空/过短、乱码、PII 隐私泄露、JSONL 格式。"""
    text = content or ""
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    stripped = text.strip()
    char_count = len(stripped)
    line_count = len(stripped.splitlines()) if stripped else 0
    issues: list[dict[str, str]] = []

    if char_count == 0:
        issues.append({"code": "empty_text", "severity": "high", "message": "文本内容为空"})
    elif char_count < 12:
        issues.append({"code": "too_short", "severity": "medium", "message": f"文本过短（仅 {char_count} 字符 < 12）"})
    elif char_count > 100000:
        issues.append({"code": "too_long", "severity": "low", "message": f"文本超长（{char_count} 字符 > 100000）"})

    bad_chars = text.count("\ufffd") + sum(1 for ch in text if ord(ch) < 32 and ch not in "\n\r\t")
    if char_count > 0 and (bad_chars / max(len(text), 1)) > 0.02:
        issues.append({"code": "garbled_text", "severity": "high", "message": f"检测到乱码/控制字符（{bad_chars} 处）"})

    phones = _PHONE_RE.findall(text)
    emails = _EMAIL_RE.findall(text)
    idcards = _IDCARD_RE.findall(text)
    if phones or emails or idcards:
        parts = []
        if phones:
            parts.append(f"手机号 {len(phones)} 处")
        if emails:
            parts.append(f"邮箱 {len(emails)} 处")
        if idcards:
            parts.append(f"证件号 {len(idcards)} 处")
        issues.append({
            "code": "pii_leak",
            "severity": "high",
            "message": f"检测到潜在敏感隐私信息（PII）：{'、'.join(parts)}",
        })

    if filename.lower().endswith(".jsonl") and stripped:
        bad_lines = 0
        for line in stripped.splitlines():
            if not line.strip():
                continue
            try:
                json.loads(line)
            except ValueError:
                bad_lines += 1
        if bad_lines:
            issues.append({"code": "invalid_jsonl", "severity": "high", "message": f"JSONL 存在 {bad_lines} 行非法 JSON"})

    status = "ok"
    if any(i["severity"] == "high" for i in issues):
        status = "error"
    elif issues:
        status = "warning"

    return {
        "sha256": sha,
        "char_count": char_count,
        "line_count": line_count,
        "quality_status": status,
        "issues": issues,
    }


def _meta_to_asset(item_id: str, meta: dict[str, Any], doc: str | None = None, similarity: float | None = None) -> dict[str, Any]:
    issues = []
    if meta.get("quality_issues_json"):
        try:
            issues = json.loads(meta["quality_issues_json"])
        except ValueError:
            issues = []
    bbox = None
    if meta.get("bbox_json"):
        try:
            bbox = json.loads(meta["bbox_json"])
        except ValueError:
            bbox = None
    out: dict[str, Any] = {
        "asset_id": item_id,
        "dataset_id": int(meta.get("dataset_id", 0)),
        "version_id": int(meta.get("version_id", 0)),
        "modality": meta.get("modality", "text"),
        "sample_no": meta.get("sample_no", ""),
        "title": meta.get("title", ""),
        "label": meta.get("label", ""),
        "filename": meta.get("filename", ""),
        "sha256": meta.get("sha256", ""),
        "file_size": int(meta.get("file_size", 0)),
        "width": int(meta.get("width", 0)),
        "height": int(meta.get("height", 0)),
        "brightness": float(meta.get("brightness", 0.0)),
        "sharpness": float(meta.get("sharpness", 0.0)),
        "char_count": int(meta.get("char_count", 0)),
        "quality_status": meta.get("quality_status", "ok"),
        "issues": issues,
        "bbox": bbox,
        "text_preview": doc or meta.get("text_preview", ""),
        "created_at": meta.get("created_at", ""),
        "preview_data_url": None,
    }
    if similarity is not None:
        out["similarity"] = round(float(similarity), 4)
    # 若为图像资产，附带轻量缩略图 data URL（无需绕过认证即可在前端稳定展示）
    if out["modality"] == "image" and out["filename"]:
        thumb_path = media_dir(out["dataset_id"]) / f"thumb_{out['filename']}.jpg"
        if thumb_path.is_file():
            b64 = base64.b64encode(thumb_path.read_bytes()).decode("ascii")
            out["preview_data_url"] = f"data:image/jpeg;base64,{b64}"
    return out


def get_status() -> dict[str, Any]:
    img_col = _get_collection(IMAGE_COLLECTION)
    txt_col = _get_collection(TEXT_COLLECTION)
    return {
        "engine": "ChromaDB",
        "version": getattr(chromadb, "__version__", "unknown"),
        "mode": "persistent_local",
        "persist_dir": str(chroma_dir().relative_to(ROOT_DIR)) if chroma_dir().is_relative_to(ROOT_DIR) else str(chroma_dir()),
        "embedding_mode": embedding_mode(),
        "embedding_model": settings.EMBEDDING_MODEL if embedding_mode() == "external_api" else "local-multimodal-256d (Pillow+Ngram)",
        "embedding_dim": EMBED_DIM,
        "distance_metric": "cosine",
        "collections": {
            IMAGE_COLLECTION: img_col.count(),
            TEXT_COLLECTION: txt_col.count(),
        },
        "total_vectors": img_col.count() + txt_col.count(),
    }


def add_image_asset(
    dataset_id: int,
    raw_bytes: bytes,
    filename: str,
    label: str = "",
    caption: str = "",
    sample_no: str = "",
    bbox: dict | None = None,
    asset_id: str | None = None,
) -> dict[str, Any]:
    report = inspect_image_bytes(raw_bytes, filename, bbox=bbox)
    aid = asset_id or f"img_{dataset_id}_{uuid.uuid4().hex[:10]}"
    ext = Path(filename).suffix.lower() or ".png"
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        ext = ".png"
    stored_name = f"{aid}{ext}"
    d_dir = media_dir(dataset_id)
    (d_dir / stored_name).write_bytes(raw_bytes)

    thumb_url = None
    doc_text = " ".join(x for x in [sample_no, label, caption, Path(filename).stem] if x).strip() or stored_name
    if report["valid_image"] and report["image"] is not None:
        img = report["image"]
        vec = embed_image(img, caption=doc_text)
        copy = img.convert("RGB").copy()
        copy.thumbnail((360, 240), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        copy.save(buf, format="JPEG", quality=84)
        (d_dir / f"thumb_{stored_name}.jpg").write_bytes(buf.getvalue())
        thumb_url = f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
    else:
        vec = embed_text(doc_text)

    meta = {
        "dataset_id": int(dataset_id),
        "version_id": 0,
        "modality": "image",
        "sample_no": sample_no or aid[-6:].upper(),
        "title": caption or Path(filename).stem,
        "label": label or "",
        "filename": stored_name,
        "sha256": report["sha256"],
        "file_size": len(raw_bytes),
        "width": report["width"],
        "height": report["height"],
        "brightness": report["brightness"],
        "sharpness": report["sharpness"],
        "char_count": 0,
        "quality_status": report["quality_status"],
        "quality_issues_json": json.dumps(report["issues"], ensure_ascii=False),
        "bbox_json": json.dumps(bbox, ensure_ascii=False) if bbox else "",
        "text_preview": caption or filename,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    col = _get_collection(IMAGE_COLLECTION)
    col.upsert(ids=[aid], embeddings=[vec], documents=[doc_text], metadatas=[meta])
    asset = _meta_to_asset(aid, meta, doc=doc_text)
    if thumb_url:
        asset["preview_data_url"] = thumb_url
    return asset


def add_text_asset(
    dataset_id: int,
    content: str,
    title: str = "",
    filename: str = "",
    label: str = "",
    sample_no: str = "",
    modality: str = "text",
    version_id: int = 0,
    asset_id: str | None = None,
) -> dict[str, Any]:
    report = inspect_text_content(content, filename=filename)
    aid = asset_id or f"txt_{dataset_id}_{uuid.uuid4().hex[:10]}"
    doc_for_vec = " ".join(x for x in [title, label, content] if x).strip()
    vec = embed_text(doc_for_vec)
    meta = {
        "dataset_id": int(dataset_id),
        "version_id": int(version_id),
        "modality": modality,
        "sample_no": sample_no or aid[-6:].upper(),
        "title": title or filename or sample_no or "文本样本",
        "label": label or "",
        "filename": filename or f"{aid}.txt",
        "sha256": report["sha256"],
        "file_size": len((content or "").encode("utf-8")),
        "width": 0,
        "height": 0,
        "brightness": 0.0,
        "sharpness": 0.0,
        "char_count": report["char_count"],
        "quality_status": report["quality_status"],
        "quality_issues_json": json.dumps(report["issues"], ensure_ascii=False),
        "bbox_json": "",
        "text_preview": (content or "")[:600],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    col = _get_collection(TEXT_COLLECTION)
    col.upsert(ids=[aid], embeddings=[vec], documents=[content or ""], metadatas=[meta])
    return _meta_to_asset(aid, meta, doc=content or "")


def sync_structured_samples(dataset_id: int, version_id: int, samples: list[dict[str, Any]]) -> dict[str, Any]:
    """把指定 MySQL 版本的 sample_record 同步写入 ChromaDB，使结构化样本也可参与语义检索。"""
    col = _get_collection(TEXT_COLLECTION)
    ids: list[str] = []
    embs: list[list[float]] = []
    docs: list[str] = []
    metas: list[dict[str, Any]] = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for s in samples:
        sno = str(s.get("sample_no") or "")
        lbl = str(s.get("label") or "")
        path = str(s.get("image_path") or "")
        num = s.get("numeric_value")
        bbox = s.get("bbox_json")
        aid = f"struct_ds{dataset_id}_v{version_id}_{sno}"
        doc = f"样本 {sno} 标签 {lbl or '缺失'} 路径 {path} 数值 {num if num is not None else '无'}"
        ids.append(aid)
        embs.append(embed_text(doc))
        docs.append(doc)
        metas.append({
            "dataset_id": int(dataset_id),
            "version_id": int(version_id),
            "modality": "structured",
            "sample_no": sno,
            "title": f"{sno} · {lbl or '(无标签)'}",
            "label": lbl,
            "filename": path,
            "sha256": hashlib.sha256(doc.encode("utf-8")).hexdigest(),
            "file_size": len(doc.encode("utf-8")),
            "width": 0,
            "height": 0,
            "brightness": 0.0,
            "sharpness": 0.0,
            "char_count": len(doc),
            "quality_status": "ok" if int(s.get("is_valid", 1)) == 1 else "warning",
            "quality_issues_json": "[]",
            "bbox_json": json.dumps(bbox, ensure_ascii=False) if bbox else "",
            "text_preview": doc,
            "created_at": now_str,
        })
    if ids:
        col.upsert(ids=ids, embeddings=embs, documents=docs, metadatas=metas)
    return {"synced_count": len(ids), "version_id": version_id, "dataset_id": dataset_id}


def list_assets(dataset_id: int, modality: str = "all") -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    where_ds = {"dataset_id": int(dataset_id)}

    if modality in ("all", "image"):
        col = _get_collection(IMAGE_COLLECTION)
        res = col.get(where=where_ds, include=["metadatas", "documents"])
        for aid, meta, doc in zip(res.get("ids") or [], res.get("metadatas") or [], res.get("documents") or []):
            items.append(_meta_to_asset(aid, meta or {}, doc=doc))

    if modality in ("all", "text", "structured"):
        col = _get_collection(TEXT_COLLECTION)
        res = col.get(where=where_ds, include=["metadatas", "documents"])
        for aid, meta, doc in zip(res.get("ids") or [], res.get("metadatas") or [], res.get("documents") or []):
            m = (meta or {}).get("modality", "text")
            if modality != "all" and m != modality:
                continue
            items.append(_meta_to_asset(aid, meta or {}, doc=doc))

    items.sort(key=lambda x: (x["modality"], x["sample_no"], x["asset_id"]))
    summary = {
        "total": len(items),
        "images": sum(1 for x in items if x["modality"] == "image"),
        "texts": sum(1 for x in items if x["modality"] == "text"),
        "structured": sum(1 for x in items if x["modality"] == "structured"),
        "with_issues": sum(1 for x in items if x["quality_status"] != "ok"),
    }
    return {"summary": summary, "items": items}


def delete_asset(dataset_id: int, asset_id: str) -> bool:
    removed = False
    for col_name in (IMAGE_COLLECTION, TEXT_COLLECTION):
        col = _get_collection(col_name)
        res = col.get(ids=[asset_id], include=["metadatas"])
        if res.get("ids"):
            meta = (res.get("metadatas") or [{}])[0] or {}
            if int(meta.get("dataset_id", -1)) != int(dataset_id):
                continue
            col.delete(ids=[asset_id])
            fname = meta.get("filename") or ""
            if col_name == IMAGE_COLLECTION and fname and _SAFE_NAME_RE.fullmatch(fname):
                d_dir = media_dir(dataset_id)
                for p in (d_dir / fname, d_dir / f"thumb_{fname}.jpg"):
                    if p.is_file():
                        p.unlink(missing_ok=True)
            removed = True
    return removed


def search_vectors(
    dataset_id: int,
    query_text: str = "",
    similar_to_asset_id: str = "",
    modality: str = "all",
    top_k: int = 8,
) -> dict[str, Any]:
    """ChromaDB 余弦向量检索：支持自然语言语义检索，以及按任意资产“以图搜图 / 找相似文本”。"""
    top_k = max(1, min(int(top_k or 8), 30))
    query_vec: list[float] | None = None
    query_col_hint: str | None = None

    if similar_to_asset_id:
        for col_name in (IMAGE_COLLECTION, TEXT_COLLECTION):
            col = _get_collection(col_name)
            res = col.get(ids=[similar_to_asset_id], include=["embeddings", "metadatas"])
            embs = res.get("embeddings")
            if res.get("ids") and embs is not None and len(embs) > 0:
                query_vec = [float(x) for x in embs[0]]
                query_col_hint = col_name
                break
        if query_vec is None:
            return {"query_mode": "similar", "results": [], "total": 0}
    else:
        if not query_text.strip():
            return {"query_mode": "text", "results": [], "total": 0}
        query_vec = embed_text(query_text)

    hits: list[dict[str, Any]] = []
    targets: list[str] = []
    if query_col_hint:
        targets = [query_col_hint]
    else:
        if modality in ("all", "image"):
            targets.append(IMAGE_COLLECTION)
        if modality in ("all", "text", "structured"):
            targets.append(TEXT_COLLECTION)

    for col_name in targets:
        col = _get_collection(col_name)
        all_ds = col.get(where={"dataset_id": int(dataset_id)}, include=["metadatas"])
        ds_count = len(all_ds.get("ids") or [])
        if ds_count == 0:
            continue
        # 文本查询跨模态搜图像时，把文本投影放到图像向量的后 64 维语义段
        qvec = query_vec
        if not query_col_hint and col_name == IMAGE_COLLECTION:
            sem64 = _project_text_local(query_text, 64)
            qvec = _l2_normalize(np.concatenate([np.zeros(192, dtype=np.float32), sem64]))

        n_res = min(ds_count, top_k + (1 if similar_to_asset_id else 0))
        q = col.query(
            query_embeddings=[qvec],
            n_results=n_res,
            where={"dataset_id": int(dataset_id)},
            include=["metadatas", "documents", "distances"],
        )
        ids = (q.get("ids") or [[]])[0]
        metas = (q.get("metadatas") or [[]])[0]
        docs = (q.get("documents") or [[]])[0]
        dists = (q.get("distances") or [[]])[0]
        for aid, meta, doc, dist in zip(ids, metas, docs, dists):
            if similar_to_asset_id and aid == similar_to_asset_id:
                continue
            m = (meta or {}).get("modality", "text")
            if modality != "all" and m != modality:
                continue
            sim = max(0.0, min(1.0, 1.0 - float(dist)))
            hits.append(_meta_to_asset(aid, meta or {}, doc=doc, similarity=sim))

    hits.sort(key=lambda x: x.get("similarity", 0.0), reverse=True)
    return {
        "query_mode": "similar" if similar_to_asset_id else "text",
        "embedding_mode": embedding_mode(),
        "total": len(hits[:top_k]),
        "results": hits[:top_k],
    }


def _collect_vectors(dataset_id: int, modality: str = "all") -> list[tuple[str, dict[str, Any], str, np.ndarray]]:
    rows: list[tuple[str, dict[str, Any], str, np.ndarray]] = []
    cols = []
    if modality in ("all", "image"):
        cols.append(IMAGE_COLLECTION)
    if modality in ("all", "text", "structured"):
        cols.append(TEXT_COLLECTION)
    for col_name in cols:
        col = _get_collection(col_name)
        res = col.get(where={"dataset_id": int(dataset_id)}, include=["metadatas", "documents", "embeddings"])
        embs = res.get("embeddings")
        if embs is None:
            continue
        for aid, meta, doc, emb in zip(res.get("ids") or [], res.get("metadatas") or [], res.get("documents") or [], embs):
            m = (meta or {}).get("modality", "text")
            if modality != "all" and m != modality:
                continue
            arr = np.asarray(emb, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            if norm > 1e-12:
                arr = arr / norm
            rows.append((aid, meta or {}, doc or "", arr))
    return rows


def find_near_duplicates(dataset_id: int, threshold: float = 0.70, modality: str = "all") -> dict[str, Any]:
    """基于 ChromaDB 向量的近似重复检测（区分精确 SHA-256 重复 vs 语义/视觉近重复）。

    性能优化：
    - 单模态样本量 <= 2000：使用 NumPy BLAS 矩阵乘法（mat @ mat.T）一次性计算上三角余弦相似度；
    - 单模态样本量 > 2000：自动切换 ChromaDB HNSW top-k 近似近邻 + SHA-256 哈希桶，避免 O(N^2) 内存开销。
    """
    rows = _collect_vectors(dataset_id, modality=modality)
    by_mod: dict[str, list[tuple[str, dict[str, Any], str, np.ndarray]]] = {}
    for item in rows:
        m = item[1].get("modality", "text")
        by_mod.setdefault(m, []).append(item)

    pairs: list[dict[str, Any]] = []
    engine_strategy = "numpy_matrix"

    for mod, group in by_mod.items():
        n = len(group)
        if n < 2:
            continue
        seen_pairs: set[tuple[str, str]] = set()
        row_map = {g[0]: g for g in group}

        # 1) 精确 SHA-256 哈希桶（O(N)）
        sha_buckets: dict[str, list[int]] = {}
        for idx, (_, meta, _, _) in enumerate(group):
            sha = meta.get("sha256")
            if sha:
                sha_buckets.setdefault(sha, []).append(idx)
        for idxs in sha_buckets.values():
            if len(idxs) < 2:
                continue
            for a_pos in range(len(idxs)):
                for b_pos in range(a_pos + 1, len(idxs)):
                    i, j = idxs[a_pos], idxs[b_pos]
                    aid_a, meta_a, doc_a, vec_a = group[i]
                    aid_b, meta_b, doc_b, vec_b = group[j]
                    key = (aid_a, aid_b) if aid_a < aid_b else (aid_b, aid_a)
                    if key in seen_pairs:
                        continue
                    seen_pairs.add(key)
                    sim = float(np.dot(vec_a, vec_b))
                    pairs.append({
                        "modality": mod,
                        "duplicate_type": "exact",
                        "similarity": round(max(0.0, min(1.0, sim)), 4),
                        "asset_a": _meta_to_asset(aid_a, meta_a, doc=doc_a),
                        "asset_b": _meta_to_asset(aid_b, meta_b, doc=doc_b),
                    })

        # 2) 向量余弦近重复
        if n <= 2000:
            mat = np.stack([g[3] for g in group], axis=0)
            sim_mat = mat @ mat.T
            iu, ju = np.triu_indices(n, k=1)
            hit_mask = sim_mat[iu, ju] >= threshold
            for i, j in zip(iu[hit_mask].tolist(), ju[hit_mask].tolist()):
                aid_a, meta_a, doc_a, _ = group[i]
                aid_b, meta_b, doc_b, _ = group[j]
                key = (aid_a, aid_b) if aid_a < aid_b else (aid_b, aid_a)
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                sim = float(sim_mat[i, j])
                pairs.append({
                    "modality": mod,
                    "duplicate_type": "near_duplicate",
                    "similarity": round(max(0.0, min(1.0, sim)), 4),
                    "asset_a": _meta_to_asset(aid_a, meta_a, doc=doc_a),
                    "asset_b": _meta_to_asset(aid_b, meta_b, doc=doc_b),
                })
        else:
            engine_strategy = "chroma_hnsw"
            col_name = IMAGE_COLLECTION if mod == "image" else TEXT_COLLECTION
            col = _get_collection(col_name)
            k = min(n, 8)
            for aid_a, meta_a, doc_a, vec_a in group:
                q = col.query(
                    query_embeddings=[vec_a.tolist()],
                    n_results=k,
                    where={"dataset_id": int(dataset_id)},
                    include=["distances"],
                )
                for aid_b, dist in zip((q.get("ids") or [[]])[0], (q.get("distances") or [[]])[0]):
                    if aid_b == aid_a or aid_b not in row_map:
                        continue
                    sim = 1.0 - float(dist)
                    if sim < threshold:
                        continue
                    key = (aid_a, aid_b) if aid_a < aid_b else (aid_b, aid_a)
                    if key in seen_pairs:
                        continue
                    seen_pairs.add(key)
                    _, meta_b, doc_b, _ = row_map[aid_b]
                    pairs.append({
                        "modality": mod,
                        "duplicate_type": "near_duplicate",
                        "similarity": round(max(0.0, min(1.0, sim)), 4),
                        "asset_a": _meta_to_asset(aid_a, meta_a, doc=doc_a),
                        "asset_b": _meta_to_asset(aid_b, meta_b, doc=doc_b),
                    })

    pairs.sort(key=lambda x: x["similarity"], reverse=True)
    return {
        "threshold": threshold,
        "strategy": engine_strategy,
        "total_pairs": len(pairs),
        "pairs": pairs[:30],
    }


def find_outliers(dataset_id: int, modality: str = "all") -> dict[str, Any]:
    """按模态计算向量质心，识别远离集群中心的离群/疑似误标样本。"""
    rows = _collect_vectors(dataset_id, modality=modality)
    by_mod: dict[str, list[tuple[str, dict[str, Any], str, np.ndarray]]] = {}
    for item in rows:
        m = item[1].get("modality", "text")
        by_mod.setdefault(m, []).append(item)

    outliers: list[dict[str, Any]] = []
    for mod, group in by_mod.items():
        if len(group) < 3:
            continue
        mat = np.stack([g[3] for g in group], axis=0)
        centroid = mat.mean(axis=0)
        c_norm = float(np.linalg.norm(centroid))
        if c_norm > 1e-12:
            centroid = centroid / c_norm
        sims = [float(np.dot(g[3], centroid)) for g in group]
        mean_sim = float(np.mean(sims))
        std_sim = float(np.std(sims))
        cutoff = mean_sim - max(0.85 * std_sim, 0.08)
        for (aid, meta, doc, _), sim in zip(group, sims):
            if sim < cutoff or meta.get("quality_status") != "ok":
                reason = (
                    f"向量质心相似度偏低（{sim:.3f} < 基准 {cutoff:.3f}），疑似离群或误标"
                    if sim < cutoff
                    else "包含非结构化质量告警，建议复核"
                )
                asset = _meta_to_asset(aid, meta, doc=doc, similarity=sim)
                asset["centroid_similarity"] = round(sim, 4)
                asset["outlier_reason"] = reason
                outliers.append(asset)
    outliers.sort(key=lambda x: x["centroid_similarity"])
    return {"total": len(outliers), "items": outliers[:20]}


# ------------------------------------------------------------
# 内置演示图像 & 中文科研文本生成器（幂等，零污染 MySQL 基线）
# ------------------------------------------------------------
def _draw_scene_png(scene: str) -> bytes:
    """用 Pillow 绘制清晰的模拟道路场景 PNG（无外部网络依赖，随时可复现）。"""
    w, h = 420, 260
    if scene == "night_cone":
        img = Image.new("RGB", (w, h), (12, 16, 24))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 145, w, h], fill=(18, 20, 26))
        draw.polygon([(195, 195), (210, 148), (225, 195)], fill=(58, 30, 18))
        draw.ellipse([330, 28, 344, 42], fill=(48, 46, 36))
    elif scene == "blur_truck":
        img = Image.new("RGB", (w, h), (170, 184, 192))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 150, w, h], fill=(116, 122, 126))
        draw.rectangle([85, 80, 305, 195], fill=(92, 118, 142))
        draw.rectangle([280, 115, 345, 195], fill=(140, 152, 162))
        draw.ellipse([115, 182, 155, 218], fill=(45, 48, 52))
        draw.ellipse([265, 182, 305, 218], fill=(45, 48, 52))
        img = img.filter(ImageFilter.GaussianBlur(radius=6.5))
    elif scene == "pedestrian":
        img = Image.new("RGB", (w, h), (185, 222, 242))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 140, w, h], fill=(82, 92, 98))
        for x in range(30, 390, 55):
            draw.rectangle([x, 190, x + 32, 232], fill=(238, 242, 240))
        draw.ellipse([194, 88, 224, 118], fill=(238, 196, 164))
        draw.rectangle([190, 118, 228, 178], fill=(42, 124, 108))
        draw.line([(198, 178), (190, 224)], fill=(38, 52, 68), width=7)
        draw.line([(220, 178), (230, 224)], fill=(38, 52, 68), width=7)
    elif scene == "bicycle":
        img = Image.new("RGB", (w, h), (206, 232, 224))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 148, w, h], fill=(96, 108, 104))
        draw.ellipse([118, 158, 174, 214], outline=(32, 46, 52), width=6)
        draw.ellipse([236, 158, 292, 214], outline=(32, 46, 52), width=6)
        draw.line([(146, 186), (198, 142), (264, 186), (198, 186), (146, 186)], fill=(198, 76, 52), width=5)
        draw.ellipse([184, 82, 212, 110], fill=(232, 188, 152))
        draw.rectangle([182, 110, 216, 152], fill=(24, 104, 156))
    else:
        # 晴天道路轿车（sunny_car 与 sunny_car_dup 共享主体结构、微调亮度/压缩，用于视觉近重复演示）
        delta = 6 if scene == "sunny_car_dup" else 0
        img = Image.new("RGB", (w, h), (166 + delta, 214 + delta, 240))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 142, w, h], fill=(74 + delta, 84 + delta, 90))
        draw.line([(0, 200), (w, 200)], fill=(236, 212, 92), width=4)
        draw.polygon([(118, 148), (154, 102), (272, 102), (314, 148)], fill=(34 + delta, 128, 112))
        draw.rectangle([92, 145, 336, 192], fill=(22 + delta, 112, 98))
        draw.rectangle([162, 110, 214, 142], fill=(208, 236, 246))
        draw.rectangle([222, 110, 266, 142], fill=(208, 236, 246))
        draw.ellipse([122, 174, 166, 218], fill=(30, 34, 38))
        draw.ellipse([264, 174, 308, 218], fill=(30, 34, 38))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def seed_demo_unstructured(dataset_id: int) -> dict[str, Any]:
    """为指定数据集幂等写入 6 张演示图像 + 5 条中文科研文本（写入 uploads/media + ChromaDB）。"""
    demo_images = [
        ("IMG_001", "sunny_car", "car", "晴天城市主干道白色小轿车检测样本", {"x": 90, "y": 100, "w": 250, "h": 120}),
        ("IMG_002", "pedestrian", "pedestrian", "斑马线路口行人过街样本", {"x": 180, "y": 82, "w": 62, "h": 146}),
        ("IMG_003", "bicycle", "bicycle", "非机动车道骑行者样本（标注框越界示例）", {"x": 115, "y": 80, "w": 360, "h": 145}),
        ("IMG_004", "sunny_car_dup", "car", "晴天城市主干道小轿车样本（轻微亮度变化近重复）", {"x": 92, "y": 100, "w": 248, "h": 120}),
        ("IMG_005", "night_cone", "cone", "夜间弱光施工锥桶检测样本（过暗告警）", {"x": 190, "y": 144, "w": 42, "h": 54}),
        ("IMG_006", "blur_truck", "truck", "雨雾高速路段卡车模糊样本（清晰度告警）", {"x": 82, "y": 78, "w": 266, "h": 142}),
    ]
    demo_texts = [
        (
            "TXT_001",
            "car",
            "晴天主干道车辆标注规范",
            "晴天城市主干道场景下，所有可见度超过 30% 的轿车与货车均须完整框选车轮与车顶，禁止遗漏后排半遮挡车辆。",
        ),
        (
            "TXT_002",
            "car",
            "城市主干道晴朗天气车辆标注说明（近重复）",
            "晴朗天气城市主干道场景中，凡可见度大于 30% 的轿车与货车都必须完整框选车顶和车轮，不得遗漏后排半遮挡车辆。",
        ),
        (
            "TXT_003",
            "pedestrian",
            "夜间弱光路口行人检测误报复盘",
            "夜间弱光路口场景中，反光护栏与广告灯箱容易被模型误检为行人，建议补充暗光行人负样本并复核历史基线实验。",
        ),
        (
            "TXT_004",
            "truck",
            "外包数据回传验收记录（含 PII 隐私告警）",
            "外包采集批次已回传 200 帧卡车道路图像，采集负责人联系方式 13800138000，验收邮箱 ops.team@example.com，请脱敏后再入库。",
        ),
        (
            "TXT_005",
            "cone",
            "残缺备注片段（过短告警）",
            "锥桶异常",
        ),
    ]

    created_imgs = []
    for sno, scene, label, caption, bbox in demo_images:
        raw = _draw_scene_png(scene)
        asset = add_image_asset(
            dataset_id=dataset_id,
            raw_bytes=raw,
            filename=f"{sno.lower()}.png",
            label=label,
            caption=caption,
            sample_no=sno,
            bbox=bbox,
            asset_id=f"demo_img_{dataset_id}_{sno}",
        )
        created_imgs.append(asset["asset_id"])

    created_txts = []
    for sno, label, title, content in demo_texts:
        asset = add_text_asset(
            dataset_id=dataset_id,
            content=content,
            title=title,
            filename=f"{sno.lower()}.txt",
            label=label,
            sample_no=sno,
            asset_id=f"demo_txt_{dataset_id}_{sno}",
        )
        created_txts.append(asset["asset_id"])

    return {
        "dataset_id": dataset_id,
        "images_seeded": len(created_imgs),
        "texts_seeded": len(created_txts),
        "total_seeded": len(created_imgs) + len(created_txts),
    }


# ------------------------------------------------------------
# 非结构化异常统一聚合（打通「质检体检 → 异常样本明细」）+ 线上修复 / 脱敏 / 豁免
# ------------------------------------------------------------
_ISSUE_RULE_LABELS: dict[str, str] = {
    "empty_file": "空图像文件",
    "corrupted_image": "图像损坏",
    "low_resolution": "分辨率过低",
    "extreme_aspect": "宽高比异常",
    "too_dark": "图像过暗",
    "overexposed": "图像过曝",
    "low_contrast": "对比度过低",
    "blurry_image": "图像模糊失焦",
    "bbox_out_of_bounds": "标注框越界",
    "bbox_invalid": "标注框非法",
    "empty_text": "空文本",
    "too_short": "文本过短",
    "too_long": "文本超长",
    "garbled_text": "乱码/控制字符",
    "pii_leak": "PII 隐私泄露",
    "invalid_jsonl": "JSONL 格式错误",
    "near_duplicate": "视觉/语义近重复",
    "exact": "精确重复",
}


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if not raw or not isinstance(raw, str):
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except ValueError:
        return {}


def _parse_json_list(raw: Any) -> list[Any]:
    if not raw or not isinstance(raw, str):
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except ValueError:
        return []


def _format_asset_metrics(asset: dict[str, Any]) -> str:
    if asset["modality"] == "image":
        parts = []
        if asset["width"] > 0 and asset["height"] > 0:
            parts.append(f"尺寸 {asset['width']}×{asset['height']}")
        parts.append(f"亮度 {asset['brightness']:.1f}")
        parts.append(f"清晰度 {asset['sharpness']:.1f}")
        if asset.get("bbox"):
            b = asset["bbox"]
            parts.append(f"框({b.get('x')},{b.get('y')},{b.get('w')}×{b.get('h')})")
        return " · ".join(parts)
    return f"字数 {asset['char_count']} · 大小 {asset['file_size']}B"


def _compute_quality_status(issues: list[dict[str, str]], waived_map: dict[str, str]) -> str:
    active = [i for i in issues if i.get("code") not in waived_map and "*" not in waived_map]
    if any(i.get("severity") == "high" for i in active):
        return "error"
    if active:
        return "warning"
    return "ok"


def redact_pii_text(text: str) -> str:
    """对文本中的中文手机号、18 位证件号与邮箱执行自动脱敏替换。"""
    out = _PHONE_RE.sub(lambda m: f"{m.group(0)[:3]}****{m.group(0)[-4:]}", text or "")
    out = _IDCARD_RE.sub(lambda m: f"{m.group(0)[:6]}********{m.group(0)[-4:]}", out)
    out = _EMAIL_RE.sub("[已脱敏邮箱]", out)
    return out


def list_unstructured_issues(
    dataset_id: int,
    include_duplicates: bool = True,
    threshold: float = 0.70,
) -> dict[str, Any]:
    """将指定数据集下图像/文本的非结构化质量告警、近重复对及已修复/已豁免记录展平为统一异常清单。"""
    where_ds = {"dataset_id": int(dataset_id)}
    items: list[dict[str, Any]] = []
    img_count = 0
    txt_count = 0
    waived_by_asset: dict[str, dict[str, str]] = {}

    for col_name in (IMAGE_COLLECTION, TEXT_COLLECTION):
        col = _get_collection(col_name)
        res = col.get(where=where_ds, include=["metadatas", "documents"])
        for aid, meta, doc in zip(res.get("ids") or [], res.get("metadatas") or [], res.get("documents") or []):
            m_dict = meta or {}
            mod = m_dict.get("modality", "image" if col_name == IMAGE_COLLECTION else "text")
            if mod not in ("image", "text"):
                continue
            if mod == "image":
                img_count += 1
            else:
                txt_count += 1

            asset = _meta_to_asset(aid, m_dict, doc=doc)
            waived_map = _parse_json_dict(m_dict.get("waived_issues_json"))
            waived_by_asset[aid] = waived_map
            metrics_text = _format_asset_metrics(asset)

            # 1) 当前检出的图像/文本规则异常
            for iss in asset.get("issues") or []:
                code = iss.get("code", "unknown")
                waive_reason = waived_map.get(code) or waived_map.get("*")
                status = "waived" if waive_reason else "open"
                detail = iss.get("message", "")
                if waive_reason:
                    detail = f"{detail} | 豁免原因: {waive_reason}"
                items.append({
                    "issue_uid": f"u:{aid}:{code}",
                    "source": "unstructured",
                    "modality": mod,
                    "asset_id": aid,
                    "sample_no": asset["sample_no"],
                    "title": asset["title"],
                    "label": asset["label"],
                    "code": code,
                    "rule_label": _ISSUE_RULE_LABELS.get(code, code),
                    "severity": iss.get("severity", "medium"),
                    "status": status,
                    "detail": detail,
                    "metrics_text": metrics_text,
                    "preview_data_url": asset.get("preview_data_url"),
                    "text_preview": asset.get("text_preview", ""),
                    "bbox": asset.get("bbox"),
                    "width": asset.get("width", 0),
                    "height": asset.get("height", 0),
                    "detected_at": asset.get("created_at", ""),
                    "can_repair": code in ("bbox_out_of_bounds", "bbox_invalid", "pii_leak", "too_short", "empty_text", "garbled_text", "invalid_jsonl"),
                })

            # 2) 已修复的非结构化历史记录（保留审计轨迹）
            repaired_hist = _parse_json_list(m_dict.get("repaired_history_json"))
            for idx, rec in enumerate(repaired_hist):
                if not isinstance(rec, dict):
                    continue
                code = str(rec.get("code") or "repaired")
                items.append({
                    "issue_uid": f"r:{aid}:{code}:{idx}",
                    "source": "unstructured",
                    "modality": mod,
                    "asset_id": aid,
                    "sample_no": asset["sample_no"],
                    "title": asset["title"],
                    "label": asset["label"],
                    "code": code,
                    "rule_label": _ISSUE_RULE_LABELS.get(code, code),
                    "severity": str(rec.get("severity") or "medium"),
                    "status": "repaired",
                    "detail": str(rec.get("detail") or "已完成修复"),
                    "metrics_text": metrics_text,
                    "preview_data_url": asset.get("preview_data_url"),
                    "text_preview": asset.get("text_preview", ""),
                    "bbox": asset.get("bbox"),
                    "width": asset.get("width", 0),
                    "height": asset.get("height", 0),
                    "detected_at": str(rec.get("repaired_at") or asset.get("created_at", "")),
                    "can_repair": False,
                })

    # 3) 视觉/语义近重复检测告警（仅针对非结构化图像/文本，不重复统计结构化行；图像阈值默认取 >=0.82 降噪）
    if include_duplicates:
        for dup_mod in ("image", "text"):
            mod_th = max(threshold, 0.82) if dup_mod == "image" else threshold
            dups = find_near_duplicates(dataset_id, threshold=mod_th, modality=dup_mod)
            for pair in dups.get("pairs") or []:
                a = pair["asset_a"]
                b = pair["asset_b"]
                dup_key = f"near_duplicate:{b['asset_id']}"
                waive_reason = (
                    waived_by_asset.get(a["asset_id"], {}).get(dup_key)
                    or waived_by_asset.get(b["asset_id"], {}).get(f"near_duplicate:{a['asset_id']}")
                    or waived_by_asset.get(a["asset_id"], {}).get("near_duplicate")
                    or waived_by_asset.get(b["asset_id"], {}).get("near_duplicate")
                )
                status = "waived" if waive_reason else "open"
                sim_pct = round(float(pair["similarity"]) * 100.0, 1)
                dtype = pair["duplicate_type"]
                detail = f"与 {b['sample_no']}（{b['title']}）高度相似（余弦相似度 {sim_pct}%）"
                if waive_reason:
                    detail = f"{detail} | 豁免原因: {waive_reason}"
                items.append({
                    "issue_uid": f"dup:{a['asset_id']}:{b['asset_id']}",
                    "source": "unstructured",
                    "modality": dup_mod,
                    "asset_id": a["asset_id"],
                    "peer_asset_id": b["asset_id"],
                    "peer_sample_no": b["sample_no"],
                    "sample_no": f"{a['sample_no']} ↔ {b['sample_no']}",
                    "title": a["title"],
                    "label": a["label"],
                    "code": "near_duplicate",
                    "waive_code": dup_key,
                    "rule_label": _ISSUE_RULE_LABELS.get(dtype, "视觉/语义近重复"),
                    "severity": "high" if dtype == "exact" else "medium",
                    "status": status,
                    "detail": detail,
                    "metrics_text": f"余弦相似度 {sim_pct}% · {'SHA-256 精确一致' if dtype == 'exact' else 'ChromaDB 向量近重复'}",
                    "preview_data_url": a.get("preview_data_url"),
                    "text_preview": a.get("text_preview", ""),
                    "bbox": a.get("bbox"),
                    "width": a.get("width", 0),
                    "height": a.get("height", 0),
                    "detected_at": a.get("created_at", ""),
                    "can_repair": False,
                })

    sev_rank = {"high": 0, "medium": 1, "low": 2}
    st_rank = {"open": 0, "waived": 1, "repaired": 2}
    items.sort(key=lambda x: (st_rank.get(x["status"], 9), sev_rank.get(x["severity"], 9), x["modality"], x["sample_no"]))

    summary = {
        "total_assets": img_count + txt_count,
        "images": img_count,
        "texts": txt_count,
        "total_issues": len(items),
        "open_count": sum(1 for x in items if x["status"] == "open"),
        "waived_count": sum(1 for x in items if x["status"] == "waived"),
        "repaired_count": sum(1 for x in items if x["status"] == "repaired"),
        "image_open": sum(1 for x in items if x["status"] == "open" and x["modality"] == "image"),
        "text_open": sum(1 for x in items if x["status"] == "open" and x["modality"] == "text"),
    }
    return {"summary": summary, "items": items}


def _find_asset_record(dataset_id: int, asset_id: str) -> tuple[str, Any, dict[str, Any], str, list[float]] | None:
    for col_name in (IMAGE_COLLECTION, TEXT_COLLECTION):
        col = _get_collection(col_name)
        res = col.get(ids=[asset_id], include=["metadatas", "documents", "embeddings"])
        if res.get("ids"):
            meta = dict((res.get("metadatas") or [{}])[0] or {})
            if int(meta.get("dataset_id", -1)) != int(dataset_id):
                continue
            doc = (res.get("documents") or [""])[0] or ""
            embs = res.get("embeddings")
            vec = [float(x) for x in embs[0]] if (embs is not None and len(embs) > 0) else []
            return col_name, col, meta, doc, vec
    return None


def waive_asset_issue(dataset_id: int, asset_id: str, code: str, reason: str) -> dict[str, Any] | None:
    """豁免指定非结构化资产上的单条异常（写入 ChromaDB 元数据持久化）。"""
    found = _find_asset_record(dataset_id, asset_id)
    if not found:
        return None
    col_name, col, meta, doc, vec = found
    waived_map = _parse_json_dict(meta.get("waived_issues_json"))
    waived_map[code.strip() or "*"] = reason.strip()
    meta["waived_issues_json"] = json.dumps(waived_map, ensure_ascii=False)
    issues = _parse_json_list(meta.get("quality_issues_json"))
    meta["quality_status"] = _compute_quality_status(issues, waived_map)
    col.upsert(ids=[asset_id], embeddings=[vec], documents=[doc], metadatas=[meta])
    return _meta_to_asset(asset_id, meta, doc=doc)


def repair_asset(
    dataset_id: int,
    asset_id: str,
    bbox: dict[str, Any] | None = None,
    auto_clamp_bbox: bool = False,
    content: str | None = None,
    redact_pii: bool = False,
    title: str | None = None,
    label: str | None = None,
    repair_note: str = "",
) -> dict[str, Any] | None:
    """在线修复非结构化样本（修正越界标注框 / 文本 PII 自动脱敏 / 编辑文本），重新质检并更新 ChromaDB 向量。"""
    found = _find_asset_record(dataset_id, asset_id)
    if not found:
        return None
    col_name, col, meta, doc, vec = found
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    old_issues = _parse_json_list(meta.get("quality_issues_json"))
    old_by_code = {i.get("code"): i for i in old_issues if isinstance(i, dict)}
    waived_map = _parse_json_dict(meta.get("waived_issues_json"))
    repaired_hist = _parse_json_list(meta.get("repaired_history_json"))

    if title is not None and title.strip():
        meta["title"] = title.strip()
    if label is not None:
        meta["label"] = label.strip()

    if col_name == IMAGE_COLLECTION:
        fname = meta.get("filename") or ""
        w, h = int(meta.get("width", 0)), int(meta.get("height", 0))
        cur_bbox = _parse_json_dict(meta.get("bbox_json")) or None
        new_bbox = bbox if bbox is not None else cur_bbox
        if auto_clamp_bbox and isinstance(new_bbox, dict) and w > 0 and h > 0:
            try:
                bx = max(0, min(int(round(float(new_bbox.get("x", 0)))), w - 1))
                by = max(0, min(int(round(float(new_bbox.get("y", 0)))), h - 1))
                bw = max(1, min(int(round(float(new_bbox.get("w", 1)))), w - bx))
                bh = max(1, min(int(round(float(new_bbox.get("h", 1)))), h - by))
                new_bbox = {"x": bx, "y": by, "w": bw, "h": bh}
            except (TypeError, ValueError):
                pass
        meta["bbox_json"] = json.dumps(new_bbox, ensure_ascii=False) if new_bbox else ""

        img_path = media_dir(dataset_id) / fname if fname and _SAFE_NAME_RE.fullmatch(fname) else None
        if img_path and img_path.is_file():
            raw = img_path.read_bytes()
            report = inspect_image_bytes(raw, fname, bbox=new_bbox)
            new_issues = report["issues"]
            doc = " ".join(x for x in [meta.get("sample_no", ""), meta.get("label", ""), meta.get("title", ""), Path(fname).stem] if x).strip() or fname
            if report["valid_image"] and report["image"] is not None:
                vec = embed_image(report["image"], caption=doc)
        else:
            new_issues = [i for i in old_issues if i.get("code") not in ("bbox_out_of_bounds", "bbox_invalid")]

        meta["quality_issues_json"] = json.dumps(new_issues, ensure_ascii=False)
        meta["quality_status"] = _compute_quality_status(new_issues, waived_map)
        new_codes = {i.get("code") for i in new_issues}
        for code, old_i in old_by_code.items():
            if code not in new_codes:
                repaired_hist.append({
                    "code": code,
                    "severity": old_i.get("severity", "medium"),
                    "detail": repair_note or f"已修正标注框为 {new_bbox}，复检通过",
                    "repaired_at": now_str,
                })
        meta["repaired_history_json"] = json.dumps(repaired_hist[-20:], ensure_ascii=False)
        col.upsert(ids=[asset_id], embeddings=[vec], documents=[doc], metadatas=[meta])
        return _meta_to_asset(asset_id, meta, doc=doc)

    # 文本样本修复（PII 自动脱敏或手工编辑内容）
    new_content = content if content is not None else doc
    if redact_pii:
        new_content = redact_pii_text(new_content)
    report = inspect_text_content(new_content, filename=meta.get("filename", ""))
    new_issues = report["issues"]
    doc_for_vec = " ".join(x for x in [meta.get("title", ""), meta.get("label", ""), new_content] if x).strip()
    vec = embed_text(doc_for_vec)
    meta["sha256"] = report["sha256"]
    meta["file_size"] = len(new_content.encode("utf-8"))
    meta["char_count"] = report["char_count"]
    meta["text_preview"] = new_content[:600]
    meta["quality_issues_json"] = json.dumps(new_issues, ensure_ascii=False)
    meta["quality_status"] = _compute_quality_status(new_issues, waived_map)
    new_codes = {i.get("code") for i in new_issues}
    for code, old_i in old_by_code.items():
        if code not in new_codes:
            repaired_hist.append({
                "code": code,
                "severity": old_i.get("severity", "medium"),
                "detail": repair_note or ("已执行 PII 自动脱敏替换，复检通过" if redact_pii else "已编辑修正文本内容，复检通过"),
                "repaired_at": now_str,
            })
    meta["repaired_history_json"] = json.dumps(repaired_hist[-20:], ensure_ascii=False)
    col.upsert(ids=[asset_id], embeddings=[vec], documents=[new_content], metadatas=[meta])
    return _meta_to_asset(asset_id, meta, doc=new_content)


def get_datasets_overview(dataset_ids: set[int] | None = None) -> dict[str, Any]:
    """轻量单次元数据扫描（无缩略图磁盘 I/O）：汇总各数据集的图像/文本/结构化向量数与未解决非结构化告警数。"""
    by_ds: dict[int, dict[str, int]] = {}

    def _slot(did: int) -> dict[str, int]:
        if did not in by_ds:
            by_ds[did] = {
                "dataset_id": did,
                "images": 0,
                "texts": 0,
                "structured": 0,
                "image_open": 0,
                "text_open": 0,
                "unstructured_open": 0,
            }
        return by_ds[did]

    for col_name in (IMAGE_COLLECTION, TEXT_COLLECTION):
        col = _get_collection(col_name)
        res = col.get(include=["metadatas"])
        for meta in res.get("metadatas") or []:
            if not meta:
                continue
            did = int(meta.get("dataset_id", 0))
            if did <= 0 or (dataset_ids is not None and did not in dataset_ids):
                continue
            slot = _slot(did)
            mod = meta.get("modality", "image" if col_name == IMAGE_COLLECTION else "text")
            if mod == "image":
                slot["images"] += 1
            elif mod == "text":
                slot["texts"] += 1
            elif mod == "structured":
                slot["structured"] += 1
                continue

            waived_map = _parse_json_dict(meta.get("waived_issues_json"))
            issues = _parse_json_list(meta.get("quality_issues_json"))
            active_cnt = sum(
                1 for i in issues
                if isinstance(i, dict) and i.get("code") not in waived_map and "*" not in waived_map
            )
            if active_cnt > 0:
                if mod == "image":
                    slot["image_open"] += active_cnt
                else:
                    slot["text_open"] += active_cnt
                slot["unstructured_open"] += active_cnt

    items = sorted(by_ds.values(), key=lambda x: x["dataset_id"])
    return {
        "totals": {
            "images": sum(x["images"] for x in items),
            "texts": sum(x["texts"] for x in items),
            "structured": sum(x["structured"] for x in items),
            "unstructured_open": sum(x["unstructured_open"] for x in items),
        },
        "by_dataset": {str(x["dataset_id"]): x for x in items},
    }

