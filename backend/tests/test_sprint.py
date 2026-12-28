"""冲刺增量（T02 后端）端点测试。

原则：以只读和写端点边界检查为主；临时构造的血缘测试数据在同一事务内回滚。
依赖：13_sprint_enhance.sql 已执行（新列/新表/新视图/新函数/新过程）。
运行：cd backend && .venv312/Scripts/python.exe -m pytest tests -q
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.core.database import SessionLocal, get_db

client = TestClient(app, raise_server_exceptions=False)


def login(username: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


@pytest.fixture(scope="session")
def admin_token() -> str:
    return login("admin", "admin")


@pytest.fixture(scope="session")
def alice_token() -> str:
    return login("alice", "alice123")


@pytest.fixture(scope="session")
def bob_token() -> str:
    return login("bob", "bob123")


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ---------------- 权限矩阵 ----------------

def test_permissions_matrix(admin_token):
    r = client.get("/api/v1/projects/permissions-matrix", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["roles"] == ["viewer", "reviewer", "editor", "owner"]
    assert "质检" in data["actions"] and "发布" in data["actions"]
    assert data["matrix"]["发布"]["reviewer"] is True
    assert data["matrix"]["发布"]["editor"] is True   # editor 等级高于 reviewer
    assert data["matrix"]["发布"]["viewer"] is False
    assert data["matrix"]["归档"]["owner"] is True
    assert data["matrix"]["归档"]["reviewer"] is False


# ---------------- 批次追踪 ----------------

def test_list_batches(admin_token):
    r = client.get("/api/v1/imports/1/batches", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    rows = r.json()["data"]
    assert any(row["batch_id"] == 1 for row in rows)
    assert rows == sorted(rows, key=lambda row: row["created_at"], reverse=True)
    assert all("issue_count" in row and "operator_name" in row for row in rows)


def test_batch_issues_export(admin_token):
    r = client.get("/api/v1/imports/1/batches/1/issues-export", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert "text/csv" in r.headers["content-type"]
    assert r.content.startswith(b"\xef\xbb\xbf")
    assert "行号" in r.content.decode("utf-8-sig").splitlines()[0]


# ---------------- 规则配置 PUT ----------------

def test_update_rule_403_reviewer(bob_token):
    r = client.put("/api/v1/datasets/1/rules/1", headers=auth(bob_token), json={"enabled": 0})
    assert r.status_code == 403


def test_update_rule_200_editor(alice_token):
    # 幂等写：把既有规则 enabled 置为 1（原值即 1，无副作用）
    r = client.put("/api/v1/datasets/1/rules/1", headers=auth(alice_token), json={"enabled": 1})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["enabled"] == 1


def test_update_rule_invalid_type(alice_token):
    r = client.put("/api/v1/datasets/1/rules/1", headers=auth(alice_token), json={"rule_type": "bogus"})
    assert r.status_code == 422


# ---------------- 质量评分 / 工作台 ----------------

def test_version_quality_score(admin_token):
    r = client.get("/api/v1/versions/1/quality-score", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["version_no"] == "V1.0"
    # V1.0 有 1 条 repaired + 1 条 waived，均不计入 open → 满分 100
    assert float(data["score"]) == 100.0


def test_stats_quality_score(admin_token):
    r = client.get("/api/v1/stats/quality-score", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    rows = r.json()["data"]
    assert rows and all("current_score" in row for row in rows)


def test_workbench(admin_token):
    r = client.get("/api/v1/stats/workbench", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert {"anomaly_ranking", "score_trend", "recent_runs"} <= set(data)


def test_fn_quality_score_formula():
    """评分口径：fn_quality_score = (样本数 - open 去重样本数) / 样本数 * 100；waived/repaired 不计入。"""
    db = SessionLocal()
    try:
        row = db.execute(text("SELECT fn_quality_score(1) AS s1, fn_quality_score(2) AS s2")).mappings().first()
        assert float(row["s1"]) == 100.0
        assert float(row["s2"]) == 100.0
    finally:
        db.close()


# ---------------- 修复前后对比 ----------------

def test_repair_before_after(admin_token):
    r = client.get("/api/v1/repairs/version/1/before-after", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    rows = r.json()["data"]
    assert rows and rows[0]["repair_id"] == 1
    assert rows[0]["sample_no"] == "S003"
    assert rows[0]["field_name"] == "label"


# ---------------- 版本恢复 ----------------

def test_restore_403_reviewer(bob_token):
    r = client.post("/api/v1/versions/1/restore", headers=auth(bob_token),
                    json={"new_version_no": "V9.9"})
    assert r.status_code == 403


def test_restore_invalid_version_no(admin_token):
    r = client.post("/api/v1/versions/1/restore", headers=auth(admin_token),
                    json={"new_version_no": "bad"})
    assert r.status_code == 422


# ---------------- 实验多版本绑定 ----------------

def test_experiment_create_403_reviewer(bob_token):
    r = client.post("/api/v1/experiments", headers=auth(bob_token), json={
        "project_id": 1, "name": "X",
        "versions": [{"version_id": 1, "purpose": "train"}],
    })
    assert r.status_code == 403


def test_experiment_create_requires_versions(alice_token):
    r = client.post("/api/v1/experiments", headers=auth(alice_token),
                    json={"project_id": 1, "name": "X"})
    assert r.status_code == 422


def test_experiment_detail(admin_token):
    r = client.get("/api/v1/experiments/1", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["experiment_id"] == 1
    assert "versions" in data and "config" in data


# ---------------- 发布检查 ----------------

def test_publish_readiness_matches_database_and_permissions(admin_token, alice_token, bob_token):
    with SessionLocal() as db:
        draft_id = db.execute(text("SELECT version_id FROM dataset_version WHERE dataset_id=1 AND version_no='V1.2'")).scalar_one()
    endpoint = f"/api/v1/versions/{draft_id}/publish-readiness"
    response = client.get(endpoint, headers=auth(admin_token))
    assert response.status_code == 200, response.text
    gate = response.json()["data"]
    assert gate["blocker"] == "open_issues"
    assert gate["checked_samples"] == gate["sample_total"] == 5
    assert gate["run_id"] and gate["open_issues"] == 1
    editor = client.get(endpoint, headers=auth(alice_token)).json()["data"]
    assert editor["can_check"] and editor["can_publish"]
    reviewer = client.get(endpoint, headers=auth(bob_token)).json()["data"]
    assert reviewer["can_publish"] and not reviewer["can_check"]

    response = client.post(f"/api/v1/versions/{draft_id}/publish", headers=auth(bob_token))
    assert response.status_code == 409
    assert "存在未解决异常" in response.json()["message"]
    old = client.get("/api/v1/versions/1/publish-readiness", headers=auth(admin_token)).json()["data"]
    assert old["status"] == "released" and old["blocker"] == "not_draft"
    assert old["run_id"] is None


# ---------------- 样本级血缘 ----------------

def test_sample_lineage(admin_token):
    r = client.get("/api/v1/lineage/sample/S003", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["sample"]["sample_no"] == "S003"
    assert data["versions"], "样本应出现在版本链中"
    assert data["impact_rows"], "样本应有异常/实验影响事实"


def test_lineage_keeps_historical_risk_for_each_experiment_input(admin_token, monkeypatch):
    with SessionLocal() as db:
        # 让测试请求共用事务，退出时回滚额外的数据版本绑定。
        db.execute(text(
            "INSERT INTO experiment_version (experiment_id, version_id, purpose) "
            "VALUES (1, 2, 'val') ON DUPLICATE KEY UPDATE purpose = 'val'"
        ))
        monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)

        response = client.get("/api/v1/lineage/impact", params={"version_id": 1}, headers=auth(admin_token))
        assert response.status_code == 200, response.text
        inputs = {
            node["parent_id"]: node["purpose"] for node in response.json()["data"]["nodes"]
            if node["node_type"] == "experiment" and node["node_id"] == 1
        }
        assert inputs == {1: "train", 2: "val"}

        response = client.get("/api/v1/lineage/sample/S003", headers=auth(admin_token))
        assert response.status_code == 200, response.text
        rows = [r for r in response.json()["data"]["impact_rows"] if r["experiment_id"] == 1]
        historical = next(r for r in rows if r["version_id"] == 1 and r["issue_status"] == "repaired")
        repaired_input = next(r for r in rows if r["version_id"] == 2)
        assert historical["assessment"] == "历史输入待复核"
        assert historical["risk"] == "高"
        assert historical["repaired_to_version_id"] == 2
        assert repaired_input["purpose"] == "val"
        assert repaired_input["assessment"] != "历史输入待复核"


def test_sample_lineage_filter_and_404(admin_token):
    assert client.get("/api/v1/lineage/sample/S003?filter=resolved",
                      headers=auth(admin_token)).status_code == 200
    assert client.get("/api/v1/lineage/sample/NOPE",
                      headers=auth(admin_token)).status_code == 404


# ---------------- AI chart + conclusion ----------------

def test_ai_text_to_sql_returns_chart_conclusion(bob_token):
    r = client.post("/api/v1/ai/text-to-sql", headers=auth(bob_token),
                    json={"question": "统计各版本标签分布", "project_id": 1, "use_fallback_only": True})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert "chart" in data and "conclusion" in data
    assert data["chart"]["type"] in ("bar", "line", "pie", "table")
    assert "summary" in data["conclusion"]


def test_ai_repair_leaderboard_fallback(bob_token):
    r = client.post("/api/v1/ai/text-to-sql", headers=auth(bob_token),
                    json={"question": "最近七天谁修复最多", "project_id": 1, "use_fallback_only": True})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["mode"] == "fallback"
    assert "conclusion" in data
