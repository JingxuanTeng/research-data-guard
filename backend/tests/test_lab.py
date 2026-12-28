"""研数盾 · 数据库实验中心（/api/v1/lab/*）接口测试（ARCH §4.5 的接口用例）。

运行：cd backend && ./.venv312/Scripts/python.exe -m pytest tests -q

纪律（与 ARCH §4.5 硬约束一致）：
- **不新建 sys_user 行**（保持 sys_user=3 基线）；改密/重置用例一律作用在 alice 上，
  并在 finally / 模块兜底 fixture 中复原为 `alice123`。
- 所有写操作用例自身负责复原（视图 reset、ACL revoke、hash reseed、reset-demo）。
- **绝不真正执行恢复**：仅验证 confirm 校验（400）与不存在备份（404）等零副作用分支。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.lab_cities import ROW_COUNT, initialize
from app.core.lab_db import backup_dir_path
from app.main import app

client = TestClient(app, raise_server_exceptions=False)
API = "/api/v1"

# 全部用例都要求 15_lab_center.sql 已应用（否则 pytest.skip，不 fail）
pytestmark = pytest.mark.usefixtures("lab_schema_ready")

# alice 基础口令（基线，测试结束后必须回到这个值）
ALICE_PWD = "alice123"
_TMP_PWD_A = "labTmp2026"
_TMP_PWD_B = "labReset2026"
_BCRYPT_RE = re.compile(r"\$2b\$\d\d\$[./A-Za-z0-9]{53}")


# ------------------------------------------------------------
# 基础助手
# ------------------------------------------------------------
def _login(username: str, password: str):
    return client.post(f"{API}/auth/login", json={"username": username, "password": password})


def _token(username: str, password: str) -> str:
    r = _login(username, password)
    assert r.status_code == 200, f"登录失败 {username}: {r.status_code} {r.text}"
    return r.json()["data"]["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _user_id(admin_token: str, username: str) -> int:
    r = client.get(f"{API}/auth/users", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    for u in r.json()["data"]:
        if u["username"] == username:
            return int(u["user_id"])
    raise AssertionError(f"用户不存在：{username}")


def _draft_version_id(admin_token: str) -> int:
    """动态读取当前库中演示草稿版本 V1.2 的 version_id，兼容全新初始化的非 17 自增 ID。"""
    r = client.get(f"{API}/lab/overview", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    vid = r.json()["data"].get("draft_version_id")
    assert isinstance(vid, int) and vid > 2, f"未解析到 V1.2 draft version_id: {r.json()}"
    return vid


def _reset_alice_password(admin_token: str, new_password: str = ALICE_PWD) -> None:
    uid = _user_id(admin_token, "alice")
    r = client.post(
        f"{API}/auth/users/{uid}/reset-password",
        headers=_auth(admin_token),
        json={"new_password": new_password},
    )
    assert r.status_code == 200, f"复原 alice 口令失败：{r.status_code} {r.text}"


@pytest.fixture(scope="module")
def admin_token() -> str:
    return _token("admin", "admin")


@pytest.fixture(scope="module")
def alice_token() -> str:
    return _token("alice", ALICE_PWD)


@pytest.fixture(scope="module", autouse=True)
def _restore_alice_password_guard():
    """模块兜底：无论用例成功失败，结束时都把 alice 口令复原为 alice123。"""
    yield
    try:
        tok = _token("admin", "admin")
        _reset_alice_password(tok, ALICE_PWD)
    except Exception:  # noqa: BLE001 —— 兜底不得掩盖用例失败
        pass


# ------------------------------------------------------------
# 1. 认证门禁
# ------------------------------------------------------------
def test_lab_requires_token():
    endpoints = [
        f"{API}/lab/overview",
        f"{API}/lab/views",
        f"{API}/lab/indexes/hash",
        f"{API}/lab/routines",
        f"{API}/lab/backup-schedule",
        f"{API}/lab/innovations",
    ]
    for path in endpoints:
        r = client.get(path)
        assert r.status_code == 401, f"{path} 无 token 应 401，实际 {r.status_code}"


def test_lab_member_forbidden_write(admin_token, alice_token):
    h = _auth(alice_token)
    alice_id = _user_id(admin_token, "alice")
    draft_vid = _draft_version_id(admin_token)
    write_calls = [
        ("POST", f"{API}/lab/views/ensure", None),
        ("POST", f"{API}/lab/views/demo/update", {"id": 1, "description": "x"}),
        ("POST", f"{API}/lab/views/demo/preview", {"id": 1, "description": "x"}),
        ("POST", f"{API}/lab/views/demo/reset", {"id": 1}),
        ("POST", f"{API}/lab/indexes/hash/reseed", None),
        ("POST", f"{API}/lab/integrity/run", {"case_id": "pk_dup"}),
        ("POST", f"{API}/lab/routines/run", {"name": "fn_quality_score", "args": [draft_vid]}),
        ("POST", f"{API}/lab/triggers/demo", {"version_id": 1}),
        ("POST", f"{API}/lab/backup", None),
        ("POST", f"{API}/lab/backups/prune", {}),
        ("POST", f"{API}/lab/backups/99999999/restore", {"confirm": "RESTORE"}),
        ("PUT", f"{API}/lab/backup-schedule", {"enabled": False, "interval_hours": 6, "keep_n": 7, "daily_time": None}),
        ("POST", f"{API}/lab/acl/grant", None),
        ("POST", f"{API}/lab/acl/revoke", None),
        ("POST", f"{API}/lab/acl/test", None),
        ("POST", f"{API}/lab/concurrency/run", {"scenario": 1}),
        ("POST", f"{API}/lab/reset-demo", None),
        ("POST", f"{API}/auth/users/{alice_id}/reset-password", {"new_password": "memberTry123"}),
    ]
    for method, url, body in write_calls:
        if method == "PUT":
            r = client.put(url, headers=h, json=body)
        else:
            r = client.post(url, headers=h, json=body)
        assert r.status_code == 403, f"{method} {url} 成员应 403，实际 {r.status_code} {r.text[:200]}"
        payload = r.json()
        assert payload.get("code") == 403, f"{url} 错误体 code 应为 403：{payload}"
        assert "权限不足" in str(payload.get("message", "")), f"{url} 应返回中文权限提示：{payload}"
    # 成员尝试改他人密码后：alice 口令未被改动（用原口令仍可登录）
    assert _login("alice", ALICE_PWD).status_code == 200


# ------------------------------------------------------------
# 2. 总览基线
# ------------------------------------------------------------
def test_overview_baseline(admin_token):
    r = client.get(f"{API}/lab/overview", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    baseline = d["baseline"]
    assert baseline["all_ok"] is True, baseline
    items = {i["key"]: i for i in baseline["items"]}
    draft_vid = d["draft_version_id"]
    assert isinstance(draft_vid, int) and draft_vid > 2
    assert len(items) == 6
    assert items["dataset"]["actual"] == "1"
    assert items["dataset_version"]["actual"] == f"1:V1.0:released,2:V1.1:released,{draft_vid}:V1.2:draft"
    assert items["quality_rule"]["actual"] == "9"
    assert items["sample_record"]["actual"] == "15"
    assert items["open_issue"]["actual"] == "1"
    assert items["sys_user"]["actual"] == "3"
    assert all(i["ok"] for i in baseline["items"])
    counts = d["object_counts"]
    assert counts["base_tables"] >= 28
    assert counts["business_tables"] == 20
    assert counts["lab_tables"] == 6
    assert counts["backup_tables"] == 2
    assert counts["views"] >= 14
    assert counts["lab_views"] == 1
    assert d["is_admin"] is True
    # 能力标志：DSN 已配置则应为 true（未配置时前端显示降级，不在此处强断言）
    assert "capabilities" in d and "scheduler" in d["capabilities"]


# ------------------------------------------------------------
# 3. Tab a 视图实验
# ------------------------------------------------------------
def test_views_list_and_rows(admin_token):
    h = _auth(admin_token)
    r = client.get(f"{API}/lab/views", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["total"] == 14
    names = {i["name"]: i for i in d["items"]}
    assert "v_lab_dataset_basic" in names
    assert names["v_lab_dataset_basic"]["is_lab_view"] is True
    assert names["v_lab_dataset_basic"]["updatable"] is True

    r = client.get(f"{API}/lab/views/v_lab_dataset_basic/rows", headers=h)
    assert r.status_code == 200, r.text
    rows = r.json()["data"]
    assert rows["row_count"] == 3
    assert [row["id"] for row in rows["rows"]] == [1, 2, 3]
    assert [row["dataset_code"] for row in rows["rows"]] == ["L-001", "L-002", "L-003"]

    r = client.get(f"{API}/lab/views/v_lab_dataset_basic/definition", headers=h)
    assert r.status_code == 200, r.text
    ddl = r.json()["data"]["ddl"]
    assert "v_lab_dataset_basic" in ddl and "lab_view_dataset" in ddl

    # 非白名单（业务敏感表名）→ 404，不泄露任何数据
    r = client.get(f"{API}/lab/views/sys_user/rows", headers=h)
    assert r.status_code == 404
    assert client.get(f"{API}/lab/views/sys_user/definition", headers=h).status_code == 404


def test_lab_preview_rollback(admin_token):
    h = _auth(admin_token)
    url = f"{API}/lab/views/demo"
    before = client.post(f"{url}/query", headers=h).json()["data"]["rows"]
    row = next(r for r in before if r["id"] == 2)
    desc = "预演" if row["description"] != "预演" else "预演 2"
    res = client.post(f"{url}/preview", headers=h, json={"id": 2, "description": desc})
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["changed"] and data["synced"] and data["rolled_back"] and data["restored"]
    assert data["old_description"] == row["description"]
    assert data["base_row"]["description"] == data["view_row"]["description"] == desc
    assert client.post(f"{url}/query", headers=h).json()["data"]["rows"] == before


def test_view_update_and_reset(admin_token):
    h = _auth(admin_token)
    seed_desc = "种子描述：单表纯投影视图，可直接 UPDATE"
    # 前置归位（幂等；不依赖执行顺序）
    assert client.post(f"{API}/lab/views/demo/reset", headers=h, json={"id": 1}).status_code == 200
    desc = "pytest 视图更新演示（finally 复原）"
    try:
        r = client.post(f"{API}/lab/views/demo/update", headers=h, json={"id": 1, "description": desc})
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["affected_rows"] == 1
        assert d["changed"] is True
        assert d["synced"] is True
        assert d["id"] == 1
        assert d["view_row"]["description"] == desc
        assert d["base_row"]["description"] == desc
        # 通过视图写 → 读视图与读基表双向一致
        cur = client.get(f"{API}/lab/views/v_lab_dataset_basic/rows", headers=h).json()["data"]
        row1 = [x for x in cur["rows"] if x["id"] == 1][0]
        assert row1["description"] == desc
    finally:
        rr = client.post(f"{API}/lab/views/demo/reset", headers=h, json={"id": 1})
        assert rr.status_code == 200, rr.text
    d = rr.json()["data"]
    assert d["reset_ids"] == [1]
    assert d["rows"][0]["description"] == seed_desc
    assert d["view_rows"][0]["description"] == seed_desc
    assert d["synced"] is True


# ------------------------------------------------------------
# 4. Tab b 索引实验
# ------------------------------------------------------------
def test_indexes_stats(admin_token):
    r = client.get(f"{API}/lab/indexes", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    stats = d["stats"]
    assert stats["total"] == 61
    assert stats["unique"] == 29
    assert stats["composite"] == 21
    assert stats["explicit_idx"] == 18
    assert stats["inline_pk"] == 20
    assert stats["inline_uk"] == 9
    assert stats["inline_fk"] == 14
    assert len(d["items"]) == 61
    # 业务表（不含 lab_*/backup_*）不应出现 HASH
    assert all(i["index_type"] == "BTREE" for i in d["items"])


def test_hash_index_demo(admin_token):
    initialize()  # 模块级 TestClient 未进入 lifespan
    h = _auth(admin_token)
    r = client.get(f"{API}/lab/indexes/hash", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["table"] == "lab_hash_demo"
    assert d["engine"] == "MEMORY"
    assert d["hash_index_count"] == 1
    scan, indexed = d["benchmark"]
    assert not scan["plan"]["key"] and indexed["plan"]["key"] == "idx_lab_hash_key"
    assert scan["matches"] == indexed["matches"] == 1
    assert d["ready"] and d["rounds"] == 20
    assert d["city"]["bucket_key"] == 1816670 and d["city"]["payload"] == "CN"
    assert client.get(f"{API}/lab/indexes/hash?city_id=7", headers=h).status_code == 400
    assert min(scan["median_ms"], indexed["median_ms"]) >= 0
    hashes = [i for i in d["indexes"] if i["index_type"] == "HASH"]
    assert len(hashes) == 1
    assert hashes[0]["index_name"] == "idx_lab_hash_key"
    assert hashes[0]["columns"] == ["bucket_key"]
    assert d["rows"] == ROW_COUNT
    assert d["btree_contrast"]["index_name"] == "idx_issue_dashboard"
    assert d["btree_contrast"]["index_type"] == "BTREE"
    assert d["explain"]["rows"] and d["explain_forced"]["rows"]

    r = client.post(f"{API}/lab/indexes/hash/reseed", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["rows_after"] == ROW_COUNT
    assert "rows_before" in d
    # 重建后仍是完整快照，支持切换城市
    again = client.get(f"{API}/lab/indexes/hash?city_id=2988507", headers=h).json()["data"]
    assert again["city"]["name"] == "巴黎"
    assert again["rows"] == ROW_COUNT and again["hash_index_count"] == 1


# ------------------------------------------------------------
# 5. Tab c 完整性实验
# ------------------------------------------------------------
def test_integrity_trial(admin_token):
    headers = _auth(admin_token)
    url = f"{API}/lab/integrity"
    def snapshot():
        return client.get(url + "/tables", headers=headers).json()["data"]
    initial = snapshot()
    for payload, code in [
        (dict(table="parent", pid=1, name="other"), 1062),
        (dict(table="parent", pid=99, name="l-001"), 1062),
        (dict(table="child", cid=999, pid=42), 1452),
        (dict(table="child", cid=1, pid=2), 1062),
        (dict(table="child", cid=3, pid=3), 0),
        (dict(table="parent", pid=4, name="O'Brien"), 0),
    ]:
        r = client.post(url + "/trial", headers=headers, json=payload)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["ok"] and d["errno"] == code and d["rolled_back"] and d["unchanged"]
        assert d["before"] == d["after"] == initial == snapshot()
        key = payload["table"]
        assert len(d["during"][key]) == len(initial[key]) + int(not code)
    for bad in [dict(table="child", cid=-1, pid=2), dict(table="parent", pid=4, name=" ")]:
        assert client.post(url + "/trial", headers=headers, json=bad).status_code in (400, 422)


def test_integrity_cases(admin_token, admin_conn_ready):
    h = _auth(admin_token)
    cases = [
        ("pk_dup", 1062),
        ("uk_dup", 1062),
        ("fk_missing", 1452),
        ("biz_pk_dup", 1062),
        ("biz_fk_missing", 1452),
    ]
    messages: dict[str, str] = {}
    for case_id, expect_errno in cases:
        r = client.post(f"{API}/lab/integrity/run", headers=h, json={"case_id": case_id})
        assert r.status_code == 200, f"{case_id}: {r.status_code} {r.text[:300]}"
        d = r.json()["data"]
        assert d["case_id"] == case_id
        assert d["errno"] == expect_errno, f"{case_id}: {d}"
        assert d["expect_errno"] == expect_errno
        assert d["ok"] is True, f"{case_id}: {d}"
        assert d["rolled_back"] is True
        assert d["unchanged"] is True, f"{case_id}: {d['rows_before']} -> {d['rows_after']}"
        assert d["rows_before"] == d["rows_after"]
        assert d["normalized_from_1216"] is False, f"{case_id}: 应走 admin 连接取原生 1452"
        messages[case_id] = str(d["message"] or "")
    assert "lab_ref_parent" in messages["pk_dup"] or "PRIMARY" in messages["pk_dup"]
    assert "uk_lab_ref_name" in messages["uk_dup"]
    assert "fk_lab_child_parent" in messages["fk_missing"]
    assert "PRIMARY" in messages["biz_pk_dup"]
    assert "fk_sample_ver" in messages["biz_fk_missing"]

    # 非法 case_id → 422（Schema Literal 校验）
    r = client.post(f"{API}/lab/integrity/run", headers=h, json={"case_id": "not_a_case"})
    assert r.status_code == 422


# ------------------------------------------------------------
# 6. Tab d 过程与触发器实验
# ------------------------------------------------------------
def test_routines_list_and_whitelist(admin_token):
    h = _auth(admin_token)
    r = client.get(f"{API}/lab/routines", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["counts"] == {"functions": 3, "procedures": 8}
    assert len(d["functions"]) == 3
    assert len(d["procedures"]) == 8
    # 非白名单过程只展示定义、不开放调用
    by_name = {x["name"]: x for x in d["procedures"]}
    assert by_name["sp_publish_version"]["callable"] is False
    draft_vid = d["draft_version_id"]
    assert isinstance(draft_vid, int) and draft_vid > 2
    for item in d["functions"] + d["procedures"]:
        assert item["definition"] != "None"
        if item["definition"]:
            assert item["definition"].startswith("CREATE") and item["name"] in item["definition"]
    if settings.BACKUP_DATABASE_URL:
        assert "CREATE" in by_name["sp_create_version_from_batch"]["definition"]
    fn_by_name = {x["name"]: x for x in d["functions"]}
    assert fn_by_name["fn_quality_score"]["default_args"] == [draft_vid]

    def run(name: str, args: list[int]):
        return client.post(f"{API}/lab/routines/run", headers=h, json={"name": name, "args": args})

    r = run("fn_quality_score", [draft_vid])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["kind"] == "function"
    assert d["rows"][0]["result"] == 80.0
    assert d["extra_result_sets"] == 0

    r = run("sp_version_diff", [1, 2])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["kind"] == "procedure"
    assert d["row_count"] == 1

    r = run("sp_compare_experiment", [1, 2])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["row_count"] == 6

    # 写/维护过程（不在白名单）→ 400
    r = run("sp_publish_version", [draft_vid])
    assert r.status_code == 400
    # 未知名字 → 400
    r = run("sp_not_exists", [])
    assert r.status_code == 400
    # 参数个数不匹配 → 400
    r = run("fn_quality_score", [draft_vid, draft_vid + 1])
    assert r.status_code == 400
    assert "参数个数不匹配" in r.json()["message"]


def test_trigger_list_and_demo(admin_token, admin_conn_ready):
    h = _auth(admin_token)
    r = client.get(f"{API}/lab/triggers", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["total"] == 23
    assert len(d["items"]) == 23

    r = client.get(f"{API}/lab/triggers/trg_version_before_update", headers=h)
    assert r.status_code == 200, r.text
    detail = r.json()["data"]
    assert detail["name"] == "trg_version_before_update"
    assert "13_sprint_enhance.sql" in str(detail.get("source_script", ""))

    # 已发布版本 → 1644（防篡改），回滚后 version_no 不变
    r = client.post(f"{API}/lab/triggers/demo", headers=h, json={"version_id": 1})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["errno"] == 1644, d
    assert d["ok"] is True
    assert d["version_after"] == "V1.0"
    assert d["unchanged"] is True
    assert d["sqlstate"] == "45000"
    draft_vid = _draft_version_id(admin_token)
    assert d["control"] is not None
    assert d["control"]["version_id"] == draft_vid
    assert d["control"]["status"] == "draft"
    assert d["control"]["allowed"] is True

    # 仅支持演示已发布版本（1/2）→ 其他 id 一律 400
    r = client.post(f"{API}/lab/triggers/demo", headers=h, json={"version_id": draft_vid})
    assert r.status_code == 400
    r = client.post(f"{API}/lab/triggers/demo", headers=h, json={"version_id": 3})
    assert r.status_code == 400


# ------------------------------------------------------------
# 7. Tab e 备份 / 恢复 / 调度（仅守卫分支，绝不真正恢复）
# ------------------------------------------------------------
def test_backup_guard_and_download_404(admin_token):
    h = _auth(admin_token)
    backup_dir: Path = backup_dir_path()
    files_before = sorted(p.name for p in backup_dir.glob("*.sql")) if backup_dir.exists() else []
    records_before = client.get(f"{API}/lab/backups", headers=h, params={"limit": 200})
    assert records_before.status_code == 200, records_before.text
    n_records_before = len(records_before.json()["data"]["items"])

    # 无 confirm / 空 confirm → 400，且零副作用（不产生文件、不产生记录）
    r = client.post(f"{API}/lab/backups/99999999/restore", headers=h, json={})
    assert r.status_code == 400, r.text
    assert "需输入 RESTORE 确认" in r.json()["message"]

    r = client.post(f"{API}/lab/backups/99999999/restore", headers=h)
    assert r.status_code == 400
    assert "需输入 RESTORE 确认" in r.json()["message"]

    # 小写 confirm 不接受（必须原样 RESTORE）
    r = client.post(f"{API}/lab/backups/99999999/restore", headers=h, json={"confirm": "restore"})
    assert r.status_code == 400
    assert "需输入 RESTORE 确认" in r.json()["message"]

    # 不存在的备份 id：下载 404；带正确确认词恢复也仅 404（不存在记录，无副作用）
    r = client.get(f"{API}/lab/backups/99999999/download", headers=h)
    assert r.status_code == 404
    r = client.post(f"{API}/lab/backups/99999999/restore", headers=h, json={"confirm": "RESTORE"})
    assert r.status_code == 404
    assert "备份记录不存在" in r.json()["message"]

    # 校验：备份目录与备份记录行数完全未变
    files_after = sorted(p.name for p in backup_dir.glob("*.sql")) if backup_dir.exists() else []
    assert files_after == files_before, "守卫分支不应产生任何备份文件"
    records_after = client.get(f"{API}/lab/backups", headers=h, params={"limit": 200})
    assert len(records_after.json()["data"]["items"]) == n_records_before

    # 调度配置读取（登录可读）
    r = client.get(f"{API}/lab/backup-schedule", headers=h)
    assert r.status_code == 200, r.text
    sched = r.json()["data"]
    assert "enabled" in sched and "interval_hours" in sched and "keep_n" in sched


# ------------------------------------------------------------
# 8. Tab f 自主存取控制实验
# ------------------------------------------------------------
def test_acl_cycle(admin_token, admin_conn_ready):
    h = _auth(admin_token)

    def acl_test() -> dict:
        r = client.post(f"{API}/lab/acl/test", headers=h)
        assert r.status_code == 200, r.text
        return r.json()["data"]

    # 前置：若上次残留已授权，先回收复原
    first = acl_test()
    if first.get("authorized"):
        r = client.post(f"{API}/lab/acl/revoke", headers=h)
        assert r.status_code == 200, r.text

    try:
        # 1) 未授权基线 → 1142
        d = acl_test()
        assert d["authorized"] is False
        assert d["errno"] == 1142
        assert d["sqlstate"] == "42000"
        assert d["row_count"] == 0

        # 2) GRANT → 以 rdg_lab_demo 连接可读 2 行
        r = client.post(f"{API}/lab/acl/grant", headers=h)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["granted"] is True
        assert d["probe"]["authorized"] is True
        assert d["probe"]["row_count"] == 2
        assert any("SELECT ON `research_data_guard`.`lab_acl_demo`" in g or
                   "SELECT ON research_data_guard.lab_acl_demo" in g for g in d["grants"])

        # 3) 授权后探测 → 2 行
        d = acl_test()
        assert d["authorized"] is True
        assert d["row_count"] == 2

        # 4) REVOKE → 回到 1142
        r = client.post(f"{API}/lab/acl/revoke", headers=h)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["revoked"] is True
        assert d["probe"]["authorized"] is False
        assert d["probe"]["errno"] == 1142

        # 5) 收尾：回到未授权基线的 1142
        d = acl_test()
        assert d["authorized"] is False
        assert d["errno"] == 1142
    finally:
        # 兜底：确保授权被回收（多次 revoke 若已无授权 → 409，忽略即可）
        try:
            probe = acl_test()
            if probe.get("authorized"):
                client.post(f"{API}/lab/acl/revoke", headers=h)
        except Exception:  # noqa: BLE001
            pass


def test_acl_accounts_and_grants(admin_token, admin_conn_ready):
    h = _auth(admin_token)
    r = client.get(f"{API}/lab/acl/accounts", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["account_count"] == 6
    assert d["row_count"] == 9
    assert len(d["items"]) == 9
    # 响应字符串绝不泄露口令哈希字段/内容
    assert "authentication_string" not in r.text
    assert "$2b$" not in r.text

    r = client.get(f"{API}/lab/acl/grants", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    by_key = {(a["user"], a["host"]): a for a in d["accounts"]}
    # 口径与 PRD F1 对齐（按 6 个用户名 × host 变体共 9 行）：
    #   rdg_ro@localhost：USAGE + 库级 SELECT + 4 条例程级 EXECUTE = 6 行（4 条 E13 恢复后必须仍在，见 F3）
    #   rdg_app@localhost：USAGE + 库级 DML/EXECUTE = 2 行
    #   rdg_ai_ro：USAGE + 27 项白名单表/视图 SELECT = 28 行（PRD F1 的「28 行」口径），且不含 sys_user
    ro_lh = by_key[("rdg_ro", "localhost")]
    assert ro_lh["line_count"] == 6, ro_lh
    assert ro_lh["object_grant_count"] == 5
    assert sum(1 for g in ro_lh["grants"] if g.startswith("GRANT EXECUTE")) == 4
    assert by_key[("rdg_app", "localhost")]["line_count"] == 2
    for host in ("localhost", "%"):
        ai = by_key[("rdg_ai_ro", host)]
        assert ai["line_count"] == 28, (host, ai["line_count"])
        assert ai["object_grant_count"] == 27
        assert ai["has_sys_user"] is False
        assert all("sys_user" not in g for g in ai["grants"])
        assert sum(1 for g in ai["grants"] if " ON `research_data_guard`.`" in g) == 27
    assert ("rdg_lab_demo", "localhost") in by_key
    assert "authentication_string" not in r.text
    assert "$2b$" not in r.text


def test_ai_readonly_denied(admin_token):
    r = client.get(f"{API}/lab/acl/ai-readonly-check", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["denied"] is True
    assert d["errno"] == 1142
    assert d["account"] == "rdg_ai_ro"


# ------------------------------------------------------------
# 9. Tab g 并发控制实验
# ------------------------------------------------------------
def test_concurrency_scenarios(admin_token, admin_conn_ready):
    h = _auth(admin_token)
    t0 = time.perf_counter()

    # 场景 1：FOR UPDATE 阻塞时序 → 等待 >= 1000ms，终值 110
    r = client.post(f"{API}/lab/concurrency/run", headers=h, json={"scenario": 1})
    assert r.status_code == 200, r.text
    d1 = r.json()["data"]
    assert d1["pass"] is True, d1
    assert d1["final"]["balance"] == 110
    assert d1["waited_ms"] >= 1000

    # 场景 2：NOWAIT 立即失败 3572，A 提交后 B 重试成功 → 终值 100
    r = client.post(f"{API}/lab/concurrency/run", headers=h, json={"scenario": 2})
    assert r.status_code == 200, r.text
    d2 = r.json()["data"]
    assert d2["pass"] is True, d2
    assert d2["first"]["errno"] == 3572
    assert d2["retry"]["ok"] is True
    assert d2["final"]["balance"] == 100

    # 场景 3：丢失更新(110) vs FOR UPDATE 串行化(120)
    r = client.post(f"{API}/lab/concurrency/run", headers=h, json={"scenario": 3})
    assert r.status_code == 200, r.text
    d3 = r.json()["data"]
    assert d3["pass"] is True, d3
    assert len(d3["rounds"]) == 2
    assert d3["rounds"][0]["mode"] == "no_lock"
    assert d3["rounds"][0]["final"] == 110
    assert d3["rounds"][1]["mode"] == "for_update"
    assert d3["rounds"][1]["final"] == 120

    elapsed = time.perf_counter() - t0
    assert elapsed < 10.0, f"三场景总耗时过长：{elapsed:.2f}s"

    # 场景结束后 lab_lock_demo 已由后端复位为 100/100
    ov = client.get(f"{API}/lab/overview", headers=h).json()["data"]
    assert ov["baseline"]["all_ok"] is True


# ------------------------------------------------------------
# 10. Tab h 创新点
# ------------------------------------------------------------
def test_innovations_no_hash_leak(admin_token):
    r = client.get(f"{API}/lab/innovations", headers=_auth(admin_token))
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    pwd = d["password"]
    assert pwd["algorithm"] == "bcrypt"
    assert pwd["bcrypt_count"] == 3
    assert pwd["user_total"] == 3
    assert pwd["all_bcrypt"] is True
    assert pwd["min_len"] == 60 and pwd["max_len"] == 60
    text_all = json.dumps(d, ensure_ascii=False)
    assert _BCRYPT_RE.search(text_all) is None, "响应中泄露了 60 位 bcrypt 哈希"
    assert "authentication_string" not in text_all
    # AI 创新点：模型配置与只读账号信息
    assert "ai" in d and d["ai"]["readonly_account"] == "rdg_ai_ro"


# ------------------------------------------------------------
# 11. 认证增量：改密 / 重置 / 强度
# ------------------------------------------------------------
def test_change_password_roundtrip(admin_token, alice_token):
    h_alice = _auth(alice_token)
    h_admin = _auth(admin_token)
    try:
        # 旧密码错 → 400
        r = client.post(
            f"{API}/auth/change-password", headers=h_alice,
            json={"old_password": "wrong-old", "new_password": _TMP_PWD_A},
        )
        assert r.status_code == 400
        assert "原密码不正确" in r.json()["message"]

        # 正确旧密码 → 200
        r = client.post(
            f"{API}/auth/change-password", headers=h_alice,
            json={"old_password": ALICE_PWD, "new_password": _TMP_PWD_A},
        )
        assert r.status_code == 200, r.text
        assert r.json()["data"]["changed"] is True

        # 新口令可登录、旧口令失效
        assert _login("alice", _TMP_PWD_A).status_code == 200
        assert _login("alice", ALICE_PWD).status_code == 401

        # 审计：出现 change_password 且 detail 不含任何明文口令
        logs = client.get(f"{API}/audit", headers=h_admin, params={"limit": 100})
        assert logs.status_code == 200
        cps = [l for l in logs.json()["data"] if l["action"] == "change_password"]
        assert cps, "audit_log 未记录 change_password"
        detail = str(cps[0].get("detail") or "")
        assert _TMP_PWD_A not in detail
        assert ALICE_PWD not in detail
    finally:
        # 无论成败：用 admin 重置回基线 alice123
        _reset_alice_password(admin_token, ALICE_PWD)
    assert _login("alice", ALICE_PWD).status_code == 200
    assert _login("alice", _TMP_PWD_A).status_code == 401


def test_reset_password_by_admin(admin_token):
    h_admin = _auth(admin_token)
    alice_id = _user_id(admin_token, "alice")
    try:
        r = client.post(
            f"{API}/auth/users/{alice_id}/reset-password", headers=h_admin,
            json={"new_password": _TMP_PWD_B},
        )
        assert r.status_code == 200, r.text
        assert r.json()["data"]["reset"] is True
        assert r.json()["data"]["username"] == "alice"
        assert _login("alice", _TMP_PWD_B).status_code == 200
        assert _login("alice", ALICE_PWD).status_code == 401

        logs = client.get(f"{API}/audit", headers=h_admin, params={"limit": 100}).json()["data"]
        rps = [l for l in logs if l["action"] == "reset_password"]
        assert rps, "audit_log 未记录 reset_password"
        detail = str(rps[0].get("detail") or "")
        assert _TMP_PWD_B not in detail
        assert ALICE_PWD not in detail
    finally:
        _reset_alice_password(admin_token, ALICE_PWD)
    assert _login("alice", ALICE_PWD).status_code == 200


def test_password_strength_rules(alice_token):
    h = _auth(alice_token)
    for bad in ("abc", "abcdefgh", "12345678"):
        r = client.post(
            f"{API}/auth/change-password", headers=h,
            json={"old_password": ALICE_PWD, "new_password": bad},
        )
        assert r.status_code == 400, f"弱口令 {bad!r} 应 400，实际 {r.status_code} {r.text[:200]}"
    # 弱口令尝试后原密码未被修改
    assert _login("alice", ALICE_PWD).status_code == 200


# ------------------------------------------------------------
# 12. 演示复位幂等
# ------------------------------------------------------------
def test_reset_demo_idempotent(admin_token):
    h = _auth(admin_token)
    expect = {
        "lab_view_dataset": 3,
        "lab_hash_demo": ROW_COUNT,
        "lab_ref_parent": 3,
        "lab_ref_child": 2,
        "lab_acl_demo": 2,
        "lab_lock_demo": 2,
    }
    for _ in range(2):
        r = client.post(f"{API}/lab/reset-demo", headers=h)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["tables"] == expect, d
        assert d["revoked"] is True or d["revoked_already"] is True
    # 复位后基线守恒仍成立
    ov = client.get(f"{API}/lab/overview", headers=h).json()["data"]
    assert ov["baseline"]["all_ok"] is True
