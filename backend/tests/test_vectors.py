"""ChromaDB 向量数据库与图像/文本非结构化质检集成测试。

所有用例使用独立 tmp_path 持久化目录（不触碰 uploads/ 与 MySQL 演示基线）。
"""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.core import vector_service
from app.core.config import settings
from app.main import app


@pytest.fixture()
def isolated_vector_store(tmp_path, monkeypatch):
    """为每条测试隔离 ChromaDB 与媒体目录，测试结束复位全局单例。"""
    monkeypatch.setattr(settings, "CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(settings, "MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setattr(settings, "EMBEDDING_API_URL", "")
    monkeypatch.setattr(settings, "EMBEDDING_API_KEY", "")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "")
    vector_service._chroma_client = None
    yield tmp_path
    vector_service._chroma_client = None


def _auth(client: TestClient, username: str, password: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


def _make_clean_png_bytes(w: int = 320, h: int = 240) -> bytes:
    img = Image.new("RGB", (w, h), (150, 200, 230))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 120, w, h], fill=(70, 80, 90))
    draw.rectangle([60, 70, 220, 180], fill=(30, 130, 100), outline=(255, 255, 255), width=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_vector_status_and_idempotent_demo_seed(isolated_vector_store):
    client = TestClient(app)
    headers = _auth(client, "admin", "admin")

    st = client.get("/api/v1/vectors/status", headers=headers)
    assert st.status_code == 200
    d = st.json()["data"]
    assert d["engine"] == "ChromaDB"
    assert d["embedding_dim"] == 256
    assert d["distance_metric"] == "cosine"
    assert d["total_vectors"] == 0

    # 连续加载两次演示数据：幂等，总量保持 11（6 图 + 5 文）
    for _ in range(2):
        r = client.post("/api/v1/vectors/datasets/1/seed-demo", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["data"]["total_seeded"] == 11

    lst = client.get("/api/v1/vectors/datasets/1/assets", headers=headers)
    assert lst.status_code == 200
    payload = lst.json()["data"]
    assert payload["summary"]["images"] == 6
    assert payload["summary"]["texts"] == 5
    assert payload["summary"]["total"] == 11

    by_no = {item["sample_no"]: item for item in payload["items"]}
    # 验证内置图像/文本非结构化缺陷均被准确检出
    assert "bbox_out_of_bounds" in [i["code"] for i in by_no["IMG_003"]["issues"]]
    assert "too_dark" in [i["code"] for i in by_no["IMG_005"]["issues"]]
    assert "blurry_image" in [i["code"] for i in by_no["IMG_006"]["issues"]]
    assert "pii_leak" in [i["code"] for i in by_no["TXT_004"]["issues"]]
    assert "too_short" in [i["code"] for i in by_no["TXT_005"]["issues"]]
    assert by_no["IMG_001"]["preview_data_url"].startswith("data:image/jpeg;base64,")


def test_vector_search_duplicates_and_outliers(isolated_vector_store):
    client = TestClient(app)
    headers = _auth(client, "admin", "admin")
    assert client.post("/api/v1/vectors/datasets/1/seed-demo", headers=headers).status_code == 200

    # 1) 自然语言语义检索
    sr1 = client.post(
        "/api/v1/vectors/datasets/1/search",
        json={"query_text": "夜间行人", "modality": "all", "top_k": 5},
        headers=headers,
    )
    assert sr1.status_code == 200, sr1.text
    res1 = sr1.json()["data"]["results"]
    assert len(res1) >= 2
    assert res1[0]["sample_no"] == "TXT_003"

    sr2 = client.post(
        "/api/v1/vectors/datasets/1/search",
        json={"query_text": "手机号隐私", "modality": "text", "top_k": 3},
        headers=headers,
    )
    assert sr2.status_code == 200
    assert sr2.json()["data"]["results"][0]["sample_no"] == "TXT_004"

    # 2) 以图搜相似：IMG_001 首位应召回 IMG_004（轻微亮度变化近重复）
    sim = client.post(
        "/api/v1/vectors/datasets/1/search",
        json={"similar_to_asset_id": "demo_img_1_IMG_001", "modality": "image", "top_k": 3},
        headers=headers,
    )
    assert sim.status_code == 200
    sim_res = sim.json()["data"]["results"]
    assert sim_res[0]["sample_no"] == "IMG_004"
    assert sim_res[0]["similarity"] >= 0.80

    # 3) 近重复检测（默认阈值 0.70）：精确命中 IMG_001↔IMG_004 和 TXT_001↔TXT_002
    dup = client.get("/api/v1/vectors/datasets/1/duplicates", params={"threshold": 0.70}, headers=headers)
    assert dup.status_code == 200
    pairs = dup.json()["data"]["pairs"]
    pair_sets = [{p["asset_a"]["sample_no"], p["asset_b"]["sample_no"]} for p in pairs]
    assert {"IMG_001", "IMG_004"} in pair_sets
    assert {"TXT_001", "TXT_002"} in pair_sets

    # 4) 离群样本检测：夜间极暗 IMG_005 位于离群首位
    out = client.get("/api/v1/vectors/datasets/1/outliers", headers=headers)
    assert out.status_code == 200
    out_items = out.json()["data"]["items"]
    assert len(out_items) >= 1
    assert out_items[0]["sample_no"] == "IMG_005"


def test_upload_image_text_structured_sync_and_delete(isolated_vector_store):
    client = TestClient(app)
    headers = _auth(client, "admin", "admin")

    # 1) 上传正常图像 + 合法标注框
    png = _make_clean_png_bytes()
    r_ok = client.post(
        "/api/v1/vectors/datasets/1/upload-image",
        files={"file": ("clean_road.png", png, "image/png")},
        data={
            "sample_no": "IMG_CUSTOM_1",
            "label": "car",
            "caption": "测试晴天清晰道路图像",
            "bbox_json": '{"x": 50, "y": 60, "w": 160, "h": 110}',
        },
        headers=headers,
    )
    assert r_ok.status_code == 200, r_ok.text
    img_asset = r_ok.json()["data"]
    assert img_asset["quality_status"] == "ok"
    assert img_asset["width"] == 320 and img_asset["height"] == 240

    # 媒体文件读取 & 防路径穿越
    m_ok = client.get(f"/api/v1/vectors/datasets/1/media/{img_asset['filename']}", headers=headers)
    assert m_ok.status_code == 200
    assert m_ok.content == png
    m_bad = client.get("/api/v1/vectors/datasets/1/media/..%2Fsecret.txt", headers=headers)
    assert m_bad.status_code in (400, 404)

    # 2) 上传损坏图像字节 → 自动检出 corrupted_image
    r_bad_img = client.post(
        "/api/v1/vectors/datasets/1/upload-image",
        files={"file": ("broken.png", b"not-a-valid-png-stream", "image/png")},
        data={"sample_no": "IMG_BROKEN"},
        headers=headers,
    )
    assert r_bad_img.status_code == 200
    assert "corrupted_image" in [i["code"] for i in r_bad_img.json()["data"]["issues"]]

    # 3) 上传含非法 JSON 行的 .jsonl 文本文件 → 自动检出 invalid_jsonl
    r_jsonl = client.post(
        "/api/v1/vectors/datasets/1/upload-text-file",
        files={"file": ("bad.jsonl", b'{"a":1}\n{broken json\n', "application/jsonl")},
        data={"sample_no": "TXT_JSONL"},
        headers=headers,
    )
    assert r_jsonl.status_code == 200
    assert "invalid_jsonl" in [i["code"] for i in r_jsonl.json()["data"]["issues"]]

    # 4) 同步 MySQL 版本 1 结构化样本到 ChromaDB（只读 MySQL，零基线变更）
    r_sync = client.post(
        "/api/v1/vectors/datasets/1/sync-structured",
        json={"version_id": 1},
        headers=headers,
    )
    assert r_sync.status_code == 200, r_sync.text
    assert r_sync.json()["data"]["synced_count"] == 5

    # 5) 删除自定义图像资产
    r_del = client.delete(f"/api/v1/vectors/datasets/1/assets/{img_asset['asset_id']}", headers=headers)
    assert r_del.status_code == 200
    assert r_del.json()["data"]["deleted"] is True
    # 再次删除应返回 404
    r_del2 = client.delete(f"/api/v1/vectors/datasets/1/assets/{img_asset['asset_id']}", headers=headers)
    assert r_del2.status_code == 404


def test_vector_rbac_reviewer_read_only_for_writes(isolated_vector_store):
    """项目 1 中 bob 为 reviewer：可浏览/检索/查重，不可写入或删除向量资产（返回 403）。"""
    client = TestClient(app)
    admin_h = _auth(client, "admin", "admin")
    bob_h = _auth(client, "bob", "bob123")

    assert client.post("/api/v1/vectors/datasets/1/seed-demo", headers=admin_h).status_code == 200

    # reviewer 只读放行
    assert client.get("/api/v1/vectors/datasets/1/assets", headers=bob_h).status_code == 200
    assert client.post(
        "/api/v1/vectors/datasets/1/search",
        json={"query_text": "行人", "modality": "all"},
        headers=bob_h,
    ).status_code == 200
    assert client.get("/api/v1/vectors/datasets/1/duplicates", headers=bob_h).status_code == 200
    assert client.get("/api/v1/vectors/datasets/1/outliers", headers=bob_h).status_code == 200

    # reviewer 写操作被 RBAC 拦截
    assert client.post("/api/v1/vectors/datasets/1/seed-demo", headers=bob_h).status_code == 403
    assert client.post(
        "/api/v1/vectors/datasets/1/upload-text",
        json={"title": "test", "content": "这是一段测试文本，检查权限拦截"},
        headers=bob_h,
    ).status_code == 403
    assert client.delete("/api/v1/vectors/datasets/1/assets/demo_img_1_IMG_001", headers=bob_h).status_code == 403


def test_unstructured_issues_repair_redact_and_waive(isolated_vector_store):
    """验证非结构化异常聚合、图像越界框自动裁剪修复、文本 PII 自动脱敏、审核员豁免与权限边界。"""
    client = TestClient(app)
    admin_h = _auth(client, "admin", "admin")
    bob_h = _auth(client, "bob", "bob123")

    assert client.post("/api/v1/vectors/datasets/1/seed-demo", headers=admin_h).status_code == 200

    # 1) 查询统一非结构化异常清单
    r_iss = client.get("/api/v1/vectors/datasets/1/issues", headers=bob_h)
    assert r_iss.status_code == 200, r_iss.text
    d = r_iss.json()["data"]
    assert d["summary"]["open_count"] >= 7
    codes = {(it["sample_no"], it["code"]) for it in d["items"]}
    assert ("IMG_003", "bbox_out_of_bounds") in codes
    assert ("TXT_004", "pii_leak") in codes
    assert ("IMG_005", "too_dark") in codes
    assert any(it["code"] == "near_duplicate" and "IMG_001" in it["sample_no"] for it in d["items"])

    # 2) reviewer(bob) 无权修复（403），但有权豁免（200）
    r_forbid = client.post(
        "/api/v1/vectors/datasets/1/assets/demo_img_1_IMG_003/repair",
        json={"auto_clamp_bbox": True},
        headers=bob_h,
    )
    assert r_forbid.status_code == 403

    r_waive = client.post(
        "/api/v1/vectors/datasets/1/assets/demo_img_1_IMG_005/waive",
        json={"code": "too_dark", "reason": "夜间测试必需暗光样本"},
        headers=bob_h,
    )
    assert r_waive.status_code == 200, r_waive.text

    # 3) admin/editor 在线修正越界标注框（自动裁剪到 420x260 画幅内）
    r_fix_img = client.post(
        "/api/v1/vectors/datasets/1/assets/demo_img_1_IMG_003/repair",
        json={"auto_clamp_bbox": True, "repair_note": "裁剪越界标注框"},
        headers=admin_h,
    )
    assert r_fix_img.status_code == 200, r_fix_img.text
    fixed_img = r_fix_img.json()["data"]
    assert fixed_img["quality_status"] == "ok"
    assert fixed_img["bbox"]["x"] + fixed_img["bbox"]["w"] <= fixed_img["width"]

    # 4) admin/editor 一键 PII 自动脱敏（清除手机号与邮箱泄露告警）
    r_fix_txt = client.post(
        "/api/v1/vectors/datasets/1/assets/demo_txt_1_TXT_004/repair",
        json={"redact_pii": True},
        headers=admin_h,
    )
    assert r_fix_txt.status_code == 200, r_fix_txt.text
    fixed_txt = r_fix_txt.json()["data"]
    assert fixed_txt["quality_status"] == "ok"
    assert "13800138000" not in fixed_txt["text_preview"]
    assert "ops.team@example.com" not in fixed_txt["text_preview"]
    assert "138****8000" in fixed_txt["text_preview"]

    # 5) 复查异常清单：IMG_003 与 TXT_004 留存为 repaired，IMG_005 too_dark 为 waived
    r_after = client.get("/api/v1/vectors/datasets/1/issues", headers=admin_h)
    assert r_after.status_code == 200
    after_items = r_after.json()["data"]["items"]
    by_key = {(it["sample_no"], it["code"], it["status"]) for it in after_items}
    assert ("IMG_003", "bbox_out_of_bounds", "repaired") in by_key
    assert ("TXT_004", "pii_leak", "repaired") in by_key
    assert ("IMG_005", "too_dark", "waived") in by_key


def test_multimodal_overview_ai_report_audit_and_project_isolation(isolated_vector_store, monkeypatch):
    """验证多模态概览、矩阵化近重复策略、AI 全模态诊断、非结构化审计日志与项目级隔离。"""
    from app.api.v1 import datasets as datasets_mod
    from app.api.v1 import stats as stats_mod

    client = TestClient(app)
    admin_h = _auth(client, "admin", "admin")
    alice_h = _auth(client, "alice", "alice123")

    assert client.post("/api/v1/vectors/datasets/1/seed-demo", headers=admin_h).status_code == 200

    # 1) /vectors/overview 单次返回汇总（含非结构化未处理告警计数）
    r_ov = client.get("/api/v1/vectors/overview", headers=admin_h)
    assert r_ov.status_code == 200, r_ov.text
    ov = r_ov.json()["data"]
    assert ov["by_dataset"]["1"]["images"] == 6
    assert ov["by_dataset"]["1"]["texts"] == 5
    assert ov["by_dataset"]["1"]["unstructured_open"] >= 5

    # 2) 近重复检测走 NumPy 矩阵加速策略且支持精确 SHA-256 重复识别
    dup = client.get("/api/v1/vectors/datasets/1/duplicates", params={"threshold": 0.70}, headers=admin_h).json()["data"]
    assert dup["strategy"] == "numpy_matrix"

    # 3) AI 质量诊断报告融合非结构化事实与脱敏/越界框建议
    r_ai = client.post(
        "/api/v1/ai/quality-report",
        json={"version_id": 1, "use_fallback_only": True},
        headers=admin_h,
    )
    assert r_ai.status_code == 200, r_ai.text
    ai_d = r_ai.json()["data"]
    assert ai_d["facts"]["unstructured"]["images"] == 6
    assert ai_d["facts"]["unstructured"]["texts"] == 5
    assert "图像" in ai_d["summary"] and "文本" in ai_d["summary"]
    joined_recs = " ".join(ai_d["recommendations"])
    assert "PII" in joined_recs or "脱敏" in joined_recs

    # 4) 非结构化写操作同步落库 audit_log（entity_type=vector_asset）
    r_up = client.post(
        "/api/v1/vectors/datasets/1/upload-text",
        json={"sample_no": "TXT_AUD", "title": "审计验证", "content": "用于验证非结构化上传自动记录到审计日志的完整测试文本。"},
        headers=admin_h,
    )
    assert r_up.status_code == 200
    r_aud = client.get("/api/v1/audit", params={"entity_type": "vector_asset", "entity_id": 1, "limit": 5}, headers=admin_h)
    assert r_aud.status_code == 200
    aud_rows = r_aud.json()["data"]
    assert any(row["action"] == "upload_text" and "TXT_AUD" in (row["detail"] or "") for row in aud_rows)

    # 5) 项目级成员隔离：当非管理员无任何项目成员资格时，列表与看板接口均返回空且禁止跨项目访问
    monkeypatch.setattr(datasets_mod, "allowed_project_ids", lambda db, user: set())
    monkeypatch.setattr(stats_mod, "allowed_project_ids", lambda db, user: set())
    assert client.get("/api/v1/datasets", headers=alice_h).json()["data"] == []
    assert client.get("/api/v1/stats/quality-dashboard", headers=alice_h).json()["data"] == []
    assert client.get("/api/v1/stats/project-overview", headers=alice_h).json()["data"] == []


