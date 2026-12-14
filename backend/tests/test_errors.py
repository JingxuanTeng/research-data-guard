"""统一错误响应结构断言（ITEM-01）。

约定见 `app/core/errors.py`：所有非 2xx 响应体为
`{code: <HTTP 状态码>, message: <中文可读>, data: <明细|null>, detail: <同 message>}`。

覆盖：401（未认证）/ 403（越权）/ 404（资源与路由缺失）/ 409（冲突）/ 422（入参校验），
并回归成功体 `{code:0, message, data}` 不受影响。用例均只读，不写库。
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, raise_server_exceptions=False)

ERROR_KEYS = {"code", "message", "data", "detail"}


@pytest.fixture(scope="session")
def admin_token() -> str:
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


@pytest.fixture(scope="session")
def alice_token() -> str:
    r = client.post("/api/v1/auth/login", json={"username": "alice", "password": "alice123"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def assert_envelope(resp, status: int) -> dict:
    assert resp.status_code == status, resp.text[:300]
    body = resp.json()
    assert set(body) == ERROR_KEYS, f"错误体字段应统一，实际 {sorted(body)}"
    assert body["code"] == status, f"code 应为 HTTP 状态码，实际 {body['code']}"
    assert isinstance(body["message"], str) and body["message"].strip()
    assert body["detail"] == body["message"], "detail 应为 message 的兼容别名"
    assert body["data"] is None or isinstance(body["data"], (dict, list))
    return body


def test_401_envelope_keeps_www_authenticate():
    resp = client.get("/api/v1/projects")
    body = assert_envelope(resp, 401)
    assert "令牌" in body["message"]
    # OAuth2PasswordBearer 的挑战头不能被异常处理器丢掉
    assert "www-authenticate" in {k.lower() for k in resp.headers}


def test_401_login_wrong_password():
    resp = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    body = assert_envelope(resp, 401)
    assert body["message"] == "用户名或密码错误"


def test_403_envelope_role_insufficient(alice_token):
    resp = client.post("/api/v1/versions/1/archive", headers=auth(alice_token))
    body = assert_envelope(resp, 403)
    assert "owner" in body["message"]


def test_404_envelope_resource_missing(admin_token):
    body = assert_envelope(client.get("/api/v1/versions/999", headers=auth(admin_token)), 404)
    assert "版本" in body["message"]


def test_404_envelope_unknown_route(admin_token):
    """路由级 404 同样走统一结构，并把 Starlette 英文 detail 转中文。"""
    body = assert_envelope(client.get("/api/v1/no-such-endpoint", headers=auth(admin_token)), 404)
    assert body["message"] == "接口或资源不存在"


def test_409_envelope_conflict(admin_token):
    body = assert_envelope(
        client.delete("/api/v1/projects/1/members/1", headers=auth(admin_token)), 409
    )
    assert "所有者" in body["message"] or "owner" in body["message"].lower()


def test_422_envelope_literal_query(admin_token):
    resp = client.get("/api/v1/repairs/version/1?direction=sideways", headers=auth(admin_token))
    body = assert_envelope(resp, 422)
    assert body["message"].startswith("参数校验失败：")
    assert "direction" in body["message"]
    errors = body["data"]["errors"]
    assert isinstance(errors, list) and errors
    assert errors[0]["loc"][-1] == "direction"


def test_422_envelope_pydantic_schema(admin_token):
    """Pydantic 校验失败：message 可读、data.errors 保留原始 loc/msg 明细。"""
    resp = client.post(
        "/api/v1/repairs/batch",
        headers=auth(admin_token),
        json={"items": [{"issue_id": 1}]},  # 缺 new_version_no 与 items[0].field_name
    )
    body = assert_envelope(resp, 422)
    assert body["message"].startswith("参数校验失败：")
    assert "new_version_no" in body["message"] and "field_name" in body["message"]
    errors = body["data"]["errors"]
    missing = {e["loc"][-1] for e in errors}
    assert {"new_version_no", "field_name", "new_value"} <= missing
    assert all(e["loc"][0] in ("body",) for e in errors)


def test_422_envelope_business_rule(admin_token):
    """业务性 422（HTTPException 主动抛出）：走同一结构，data 为空，不强加校验前缀。"""
    resp = client.post(
        "/api/v1/repairs/batch",
        headers=auth(admin_token),
        json={"new_version_no": "V9.9", "items": []},
    )
    body = assert_envelope(resp, 422)
    assert body["message"] == "至少选择一条要修复的异常"
    assert body["data"] is None


def test_success_envelope_unchanged():
    """成功体仍为 {code:0, message, data}，不引入 detail 字段。"""
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0 and body["message"] == "ok" and body["data"]["status"] == "healthy"
    assert "detail" not in body
