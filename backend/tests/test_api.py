"""研数盾 API 冒烟测试

设计原则：**只读**。所有用例都不写库，避免污染演示数据；
写接口的权限拦截场景（403）在写库之前就被拒绝，因此同样安全。
运行：cd backend && ./.venv312/Scripts/python.exe -m pytest tests -q
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app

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


# ---------------- 认证 ----------------

def test_login_ok_for_all_demo_accounts():
    for u, p, role in [("admin", "admin", "admin"), ("alice", "alice123", "member"), ("bob", "bob123", "member")]:
        r = client.post("/api/v1/auth/login", json={"username": u, "password": p})
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["access_token"] and data["role"] == role


def test_login_wrong_password_rejected():
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


@pytest.mark.parametrize("path", ["/api/v1/projects", "/api/v1/datasets", "/api/v1/stats/quality-dashboard"])
def test_requires_token(path):
    assert client.get(path).status_code == 401


def test_users_list_hides_password(admin_token):
    r = client.get("/api/v1/auth/users", headers=auth(admin_token))
    assert r.status_code == 200
    item = r.json()["data"][0]
    assert "password" not in item and "user_id" in item


# ---------------- 只读查询 ----------------

READ_PATHS = [
    "/api/v1/projects",
    "/api/v1/projects/1",
    "/api/v1/projects/1/members",
    "/api/v1/datasets",
    "/api/v1/datasets/1",
    "/api/v1/datasets/1/schema",
    "/api/v1/datasets/1/rules",
    "/api/v1/versions/dataset/1",
    "/api/v1/versions/1",
    "/api/v1/versions/1/summary",
    "/api/v1/versions/1/samples",
    "/api/v1/issues/version/1",
    "/api/v1/experiments",
    "/api/v1/experiments/compare?a=1&b=2",
    "/api/v1/lineage/impact?version_id=1",
    "/api/v1/lineage/edges",
    "/api/v1/audit",
    "/api/v1/stats/quality-dashboard",
    "/api/v1/stats/metric-trend?metric_name=mAP50",
    "/api/v1/stats/project-overview",
    "/api/v1/stats/versions/1/issue-rate",
    "/api/v1/versions/diff?a=1&b=2",
]


@pytest.mark.parametrize("path", READ_PATHS)
def test_read_endpoints_ok(admin_token, path):
    r = client.get(path, headers=auth(admin_token))
    assert r.status_code == 200, f"{path} -> {r.status_code} {r.text[:200]}"


def test_version_summary_uses_view(admin_token):
    r = client.get("/api/v1/versions/1/summary", headers=auth(admin_token))
    data = r.json()["data"]
    assert data["version_no"] == "V1.0"
    assert "experiment_count" in data and "open_issue_count" in data


def test_quality_dashboard_fields(admin_token):
    r = client.get("/api/v1/stats/quality-dashboard", headers=auth(admin_token))
    row = r.json()["data"][0]
    for field in ("dataset_id", "version_no", "sample_count", "open_high", "issue_rate_pct"):
        assert field in row


def test_metric_trend_has_delta(admin_token):
    r = client.get("/api/v1/stats/metric-trend?metric_name=mAP50", headers=auth(admin_token))
    rows = r.json()["data"]
    assert rows, "种子数据应有 mAP50 指标"
    assert any(x["delta"] is not None for x in rows), "应有环比增量"


# ---------------- 边界 ----------------

@pytest.mark.parametrize("path,expected", [
    ("/api/v1/versions/diff?a=1&b=999", 404),
    ("/api/v1/stats/versions/999/issue-rate", 404),
    ("/api/v1/versions/999", 404),
    ("/api/v1/datasets/999", 404),
])
def test_not_found_boundaries(admin_token, path, expected):
    assert client.get(path, headers=auth(admin_token)).status_code == expected


def test_export_csv(admin_token):
    r = client.get("/api/v1/versions/1/export", headers=auth(admin_token))
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    assert r.content.startswith(b"\xef\xbb\xbf")
    assert "sample_no" in r.content.decode("utf-8-sig").splitlines()[0]


# ---------------- RBAC ----------------

def test_editor_cannot_publish(bob_token, alice_token):
    """alice=editor 无发布权（reviewer 才可），bob=reviewer 允许 —— 用归档接口测 owner 边界。"""
    r = client.post("/api/v1/versions/1/archive", headers=auth(alice_token))
    assert r.status_code == 403
    assert "owner" in r.json()["detail"]


def test_reviewer_cannot_write_dataset(alice_token, bob_token):
    """bob=reviewer 不能新增字段字典（需 editor）。"""
    r = client.post("/api/v1/datasets/1/schema",
                    headers=auth(bob_token),
                    json={"field_name": "__should_not_be_created__", "field_type": "string"})
    assert r.status_code == 403


def test_non_owner_cannot_manage_members(alice_token):
    r = client.delete("/api/v1/projects/1/members/3", headers=auth(alice_token))
    assert r.status_code == 403


def test_owner_cannot_be_removed(admin_token):
    r = client.delete("/api/v1/projects/1/members/1", headers=auth(admin_token))
    assert r.status_code == 409


# ---------------- 入参校验 ----------------

def test_batch_repair_requires_items(admin_token):
    r = client.post("/api/v1/repairs/batch", headers=auth(admin_token),
                    json={"new_version_no": "V9.9", "items": []})
    assert r.status_code == 422


def test_repairs_by_version_direction(admin_token):
    """修复记录按版本查询的三种方向。

    演示库存在唯一一条修复记录 repair_id=1：from_version_id=1 → to_version_id=2。
    - 默认（不传 direction）等价 from，兼容旧调用
    - to 以「该版本是被修复产出的新版本」为口径
    - all 为两方向并集
    """
    def query(vid: int, direction: str | None = None) -> list[dict]:
        url = f"/api/v1/repairs/version/{vid}"
        if direction is not None:
            url += f"?direction={direction}"
        r = client.get(url, headers=auth(admin_token))
        assert r.status_code == 200, r.text
        return r.json()["data"]

    default_from = query(1)
    assert query(1, "from") == default_from
    assert [x["repair_id"] for x in default_from] == [1]

    # 版本 2 是修复产出目标：from 查不到，to/all 能查到
    assert query(2, "from") == []
    assert [x["repair_id"] for x in query(2, "to")] == [1]
    assert [x["repair_id"] for x in query(2, "all")] == [1]

    # 版本 1 作为修复源：from/all 命中
    assert [x["repair_id"] for x in query(1, "all")] == [1]

    # 无关版本两个方向均为空
    assert query(999, "all") == []


def test_repairs_by_version_invalid_direction(admin_token):
    r = client.get("/api/v1/repairs/version/1?direction=sideways", headers=auth(admin_token))
    assert r.status_code == 422


def test_repairs_by_version_requires_auth():
    assert client.get("/api/v1/repairs/version/1").status_code == 401


def test_add_member_invalid_role(admin_token):
    r = client.post("/api/v1/projects/1/members", headers=auth(admin_token),
                    json={"user_id": 3, "role": "superman"})
    assert r.status_code == 422


def test_add_duplicate_member_conflict(admin_token):
    r = client.post("/api/v1/projects/1/members", headers=auth(admin_token),
                    json={"user_id": 3, "role": "viewer"})
    assert r.status_code == 409
