"""针对四项工程优化的单元测试（不污染演示库基线）。

覆盖：
1. lab_service._fetch_baseline 动态兼容非 17 的 V1.2 草稿版本 ID；
2. repairs._clone_version_samples 集合式 INSERT ... SELECT，且单条/批量修复不再逐行 flush；
3. lineage.impact_trace 兼容 experiment_version 多对多表并比较 numeric_value。
"""
from unittest.mock import MagicMock, Mock

from fastapi.testclient import TestClient

from app.api.v1 import repairs as repairs_mod
from app.core import lab_service
from app.main import app
from app.models.dataset_version import DatasetVersion
from app.models.quality_rule import QualityIssue
from app.models.sample_record import SampleRecord
from app.schemas.version import BatchRepairItem, BatchRepairRequest, RepairRequest


class _FakeBaselineCursor:
    def __init__(self, summary_row: dict, draft_row: dict | None):
        self._summary_row = summary_row
        self._draft_row = draft_row
        self._last_sql = ""

    def execute(self, sql: str, params=None):
        self._last_sql = sql

    def fetchone(self):
        if "GROUP_CONCAT" in self._last_sql:
            return self._summary_row
        return self._draft_row


def test_fetch_baseline_accepts_fresh_db_v12_id():
    """全新建库（01→15）生成 V1.2 version_id=6（而非 17）时，基线守恒仍应为 True。"""
    cur = _FakeBaselineCursor(
        summary_row={
            "dataset_cnt": 1,
            "version_cnt": 3,
            "version_rows": "1:V1.0:released,2:V1.1:released,6:V1.2:draft",
            "version_no_status": "V1.0:released,V1.1:released,V1.2:draft",
            "rule_cnt": 9,
            "sample_cnt": 15,
            "open_cnt": 1,
            "user_cnt": 3,
        },
        draft_row={"version_id": 6},
    )
    res = lab_service._fetch_baseline(cur)
    assert res["all_ok"] is True
    assert res["draft_version_id"] == 6
    ver_item = next(i for i in res["items"] if i["key"] == "dataset_version")
    assert ver_item["ok"] is True
    assert "6:V1.2:draft" in ver_item["expected"]


def test_fetch_baseline_detects_missing_v12_draft():
    """V1.2 缺失或状态被改时，基线守恒必须判 False。"""
    cur = _FakeBaselineCursor(
        summary_row={
            "dataset_cnt": 1,
            "version_cnt": 2,
            "version_rows": "1:V1.0:released,2:V1.1:released",
            "version_no_status": "V1.0:released,V1.1:released",
            "rule_cnt": 9,
            "sample_cnt": 10,
            "open_cnt": 0,
            "user_cnt": 3,
        },
        draft_row=None,
    )
    res = lab_service._fetch_baseline(cur)
    assert res["all_ok"] is False
    ver_item = next(i for i in res["items"] if i["key"] == "dataset_version")
    assert ver_item["ok"] is False


def test_repair_single_uses_set_based_clone(monkeypatch):
    """单条修复应通过 INSERT INTO sample_record ... SELECT 集合式复制，而非逐行 add SampleRecord。"""
    db = MagicMock()
    user = Mock(user_id=1, role="admin")
    issue = Mock(issue_id=18, version_id=17, status="open", sample_no="S003")
    from_ver = Mock(version_id=17, dataset_id=1, sample_count=5)
    target = Mock(sample_id=99, sample_no="S003", numeric_value=None, is_valid=0)

    def query_side_effect(model):
        q = MagicMock()
        if model is QualityIssue:
            q.filter.return_value.first.return_value = issue
        elif model is DatasetVersion:
            q.filter.return_value.first.return_value = from_ver
            q.filter_by.return_value.first.return_value = None
        elif model is SampleRecord:
            q.filter.return_value.first.return_value = target
        return q

    db.query.side_effect = query_side_effect

    added_models = []

    def fake_add(obj):
        added_models.append(type(obj))
        if isinstance(obj, DatasetVersion):
            obj.version_id = 999
            obj.version_no = "V1.3"
            obj.status = "draft"
            obj.sample_count = 5
            obj.issue_open_count = 0
            obj.parent_version_id = 17
            obj.published_at = None
            obj.created_by = 1
            obj.created_at = "2026-12-27 00:00:00"
            obj.quality_score = None
        elif hasattr(obj, "repair_id") and obj.repair_id is None:
            obj.repair_id = 55
        elif hasattr(obj, "hist_id") and obj.hist_id is None:
            obj.hist_id = 66

    db.add.side_effect = fake_add
    monkeypatch.setattr(repairs_mod, "require_version_role", lambda *a, **k: None)
    monkeypatch.setattr(repairs_mod, "_run_recheck", lambda *a, **k: {"score": 100.0, "run_id": 9, "open_issues": []})

    req = RepairRequest(
        issue_id=18, sample_no="S003", field_name="numeric_value",
        new_value="0.9", new_version_no="V1.3", repair_detail="fix",
    )
    resp = repairs_mod.repair_and_create_version(req, db=db, user=user)
    assert resp["code"] == 0
    assert SampleRecord not in added_models, "不应逐行 db.add(SampleRecord)"
    sql_calls = [str(call.args[0]) for call in db.execute.call_args_list]
    assert any("INSERT INTO sample_record" in s and "SELECT :to_vid" in s for s in sql_calls)


def test_batch_repair_uses_set_based_clone(monkeypatch):
    """批量修复应通过集合式 INSERT ... SELECT 复制样本并仅回查目标样本。"""
    db = MagicMock()
    user = Mock(user_id=1, role="admin")
    issue1 = Mock(issue_id=18, version_id=17, status="open", sample_no="S003")
    from_ver = Mock(version_id=17, dataset_id=1, sample_count=5)
    target = Mock(sample_id=99, sample_no="S003", numeric_value=None, is_valid=0)

    dv_results = iter([from_ver, None])

    def query_side_effect(model):
        q = MagicMock()
        if model is QualityIssue:
            q.filter.return_value.all.return_value = [issue1]
        elif model is DatasetVersion:
            q.filter.return_value.first.return_value = next(dv_results)
        elif model is SampleRecord:
            q.filter.return_value.all.return_value = [target]
        return q

    db.query.side_effect = query_side_effect

    added_models = []

    def fake_add(obj):
        added_models.append(type(obj))
        if isinstance(obj, DatasetVersion):
            obj.version_id = 1000
            obj.version_no = "V1.4"
            obj.status = "draft"
            obj.sample_count = 5
            obj.issue_open_count = 0
            obj.parent_version_id = 17
            obj.published_at = None
            obj.created_by = 1
            obj.created_at = "2026-12-27 00:00:00"
            obj.quality_score = None
        elif hasattr(obj, "repair_id") and obj.repair_id is None:
            obj.repair_id = 77

    db.add.side_effect = fake_add
    monkeypatch.setattr(repairs_mod, "require_version_role", lambda *a, **k: None)
    monkeypatch.setattr(repairs_mod, "_run_recheck", lambda *a, **k: {"score": 100.0, "run_id": 10, "open_issues": []})

    req = BatchRepairRequest(
        new_version_no="V1.4",
        repair_detail="batch fix",
        items=[BatchRepairItem(issue_id=18, field_name="numeric_value", new_value="0.85")],
    )
    resp = repairs_mod.batch_repair(req, db=db, user=user)
    assert resp["code"] == 0
    assert SampleRecord not in added_models, "不应逐行 db.add(SampleRecord)"
    sql_calls = [str(call.args[0]) for call in db.execute.call_args_list]
    assert any("INSERT INTO sample_record" in s and "SELECT :to_vid" in s for s in sql_calls)


def test_lineage_impact_detects_numeric_change_and_experiment_links():
    """验证 /lineage/impact 在实库上可识别 V1.1→V1.2 的 numeric_value 变更并输出完整版本/实验节点。"""
    client = TestClient(app)
    tok = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"}).json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # V1.0 issue 1 (S003): V1.0 自身 same，V1.1 label 变化 -> changed，V1.2 numeric_value=1.5 -> changed
    r = client.get("/api/v1/lineage/impact", params={"version_id": 1, "issue_id": 1}, headers=headers)
    assert r.status_code == 200, r.text
    nodes = r.json()["data"]["nodes"]
    by_label = {(n["node_type"], n["label"]): n for n in nodes}
    assert by_label[("version", "V1.0 (released)")]["sample_state"] == "same"
    assert by_label[("version", "V1.1 (released)")]["sample_state"] == "changed"
    assert by_label[("version", "V1.2 (draft)")]["sample_state"] == "changed"
    # 关联实验节点均应被追踪且不重复
    exp_nodes = [n for n in nodes if n["node_type"] == "experiment"]
    assert len(exp_nodes) >= 2
    assert len({(n["node_id"], n["parent_id"]) for n in exp_nodes}) == len(exp_nodes)
