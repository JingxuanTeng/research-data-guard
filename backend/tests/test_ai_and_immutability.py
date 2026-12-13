"""AI 只读分析与数据库防篡改安全边界测试（无污染，只读或触发器即时回滚）"""
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.v1.ai import _is_sql_scoped_to_project, validate_readonly_sql
from app.core.database import SessionLocal
from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def _login(username: str, password: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


# ---------------- 只读 SQL 静态校验单元测试 ----------------

def test_validate_readonly_sql_allows_literals_and_limit_variants():
    s1 = validate_readonly_sql("SELECT label FROM v_sample_overview WHERE project_id = 1 AND label != 'a#b' LIMIT 5 OFFSET 2")
    assert s1.count("LIMIT") == 1
    s2 = validate_readonly_sql("SELECT label FROM v_sample_overview WHERE project_id = 1 LIMIT 2, 10")
    assert s2.count("LIMIT") == 1
    s3 = validate_readonly_sql("SELECT version_no FROM v_version_overview LIMIT 999")
    assert s3.endswith("LIMIT 200")


@pytest.mark.parametrize("bad_sql", [
    "DELETE FROM sample_record",
    "SELECT * FROM sys_user",
    "SELECT * FROM v_sample_overview; DROP TABLE project",
    "SELECT * FROM v_sample_overview -- bypass",
    "UPDATE dataset_version SET status = 'draft' WHERE version_id = 1",
])
def test_validate_readonly_sql_blocks_unsafe_statements(bad_sql):
    with pytest.raises(HTTPException) as exc:
        validate_readonly_sql(bad_sql)
    assert exc.value.status_code == 400


def test_project_scope_guard():
    assert _is_sql_scoped_to_project("SELECT * FROM v_sample_overview WHERE project_id = 1", 1)
    assert not _is_sql_scoped_to_project("SELECT * FROM v_sample_overview WHERE project_id = 2", 1)
    assert not _is_sql_scoped_to_project("SELECT * FROM v_sample_overview WHERE project_id = 1 OR 1=1", 1)
    assert not _is_sql_scoped_to_project("SELECT * FROM sample_record WHERE version_id = 1", 1)


# ---------------- AI 接口与权限边界 ----------------

def test_ai_text_to_sql_fallback_and_block():
    h_bob = _login("bob", "bob123")
    r_ok = client.post(
        "/api/v1/ai/text-to-sql",
        json={"question": "统计各版本标签分布", "project_id": 1, "use_fallback_only": True},
        headers=h_bob,
    )
    assert r_ok.status_code == 200, r_ok.text
    data = r_ok.json()["data"]
    assert data["mode"] == "fallback"
    assert data["row_count"] > 0

    r_block = client.post(
        "/api/v1/ai/text-to-sql",
        json={"question": "删除所有样本数据", "project_id": 1, "use_fallback_only": True},
        headers=h_bob,
    )
    assert r_block.status_code == 400


def test_ai_execute_readonly_admin_only():
    h_bob = _login("bob", "bob123")
    h_admin = _login("admin", "admin")

    r_deny = client.post(
        "/api/v1/ai/execute-readonly",
        json={"sql": "SELECT version_no FROM v_version_overview"},
        headers=h_bob,
    )
    assert r_deny.status_code == 403

    r_ok = client.post(
        "/api/v1/ai/execute-readonly",
        json={"sql": "SELECT version_no FROM v_version_overview"},
        headers=h_admin,
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["data"]["row_count"] >= 2


def test_ai_quality_report_fallback():
    h_bob = _login("bob", "bob123")
    r = client.post(
        "/api/v1/ai/quality-report",
        json={"version_id": 2, "use_fallback_only": True},
        headers=h_bob,
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["facts"]["version"]["version_no"] == "V1.1"
    assert len(data["facts"]["label_distribution"]) > 0


# ---------------- 数据库引擎层防篡改触发器验证 ----------------

@pytest.mark.parametrize("tamper_sql", [
    "INSERT INTO sample_record(version_id, sample_no, image_path, label, bbox_json, is_valid) VALUES (1, 'T999', '/t.jpg', 'car', NULL, 1)",
    "UPDATE sample_record SET label = 'none' WHERE version_id = 1 AND sample_no = 'S001'",
    "DELETE FROM sample_record WHERE version_id = 1 AND sample_no = 'S001'",
    "INSERT INTO quality_issue(version_id, rule_id, sample_no, severity, status, detail) VALUES (1, 3, 'S001', 'low', 'open', 'tamper')",
    "UPDATE quality_issue SET status = 'open' WHERE version_id = 1",
    "DELETE FROM quality_issue WHERE version_id = 1",
    "UPDATE dataset_version SET status = 'draft' WHERE version_id = 1",
    "DELETE FROM dataset_version WHERE version_id = 1",
    "UPDATE audit_log SET detail = 'tamper' WHERE audit_id = 1",
    "DELETE FROM audit_log WHERE audit_id = 1",
    "UPDATE repair_record SET repair_detail = 'tamper' WHERE repair_id = 1",
    "DELETE FROM repair_record WHERE repair_id = 1",
    "UPDATE sample_record_hist SET new_value = 'tamper' WHERE hist_id = 1",
    "DELETE FROM sample_record_hist WHERE hist_id = 1",
])
def test_immutability_triggers_block_tampering(tamper_sql):
    db = SessionLocal()
    try:
        with pytest.raises(DBAPIError) as exc:
            db.execute(text(tamper_sql))
        assert "1644" in str(exc.value) or "禁止" in str(exc.value) or "不可" in str(exc.value)
    finally:
        db.rollback()
        db.close()
