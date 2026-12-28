"""真实 MySQL 事务内验证复核流程，退出后回滚任务、指标、审计和复跑实验。"""
import hashlib
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import engine, get_db
from app.main import app


@pytest.fixture()
def session(monkeypatch):
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            with Session(bind=conn, join_transaction_mode="create_savepoint") as db:
                monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
                yield db
        finally:
            transaction.rollback()


@pytest.fixture()
def client(session):
    with TestClient(app) as api:
        login(api, "admin", "admin")
        yield api


def login(api, name, password):
    response = api.post("/api/v1/auth/login", json={"username": name, "password": password})
    assert response.status_code == 200
    api.headers["Authorization"] = "Bearer " + response.json()["data"]["access_token"]


ROOT = "/api/v1/reviews"
ITEM = ROOT + "/1/1"


def action(client, revision, command, expected=200, **kwargs):
    response = client.post(ITEM + "/actions", json=dict(revision=revision, action=command, **kwargs))
    assert response.status_code == expected, response.text
    return response.json()["data"]


def test_review_cycle_and_archive(client):
    queue = client.get(ROOT, params={"search": "S003", "status": "pending"}).json()["data"]
    assert queue["counts"]["pending"] >= 1
    target = client.get(ROOT, params={"target_version_id": 2}).json()["data"]
    assert [(row["experiment_id"], row["repair_id"]) for row in target["items"]] == [(1, 1)]
    assert client.get(ROOT, params={"target_version_id": 999999}).json()["data"]["total"] == 0
    detail = client.get(ITEM).json()["data"]
    assert detail["item"]["purpose"] == "train"
    assert detail["sample"]["target_present"]
    label = next(x for x in detail["sample"]["fields"] if x["field"] == "label")
    assert label["changed"] and label["after"] == "bicycle"
    assert any(c["experiment_id"] == 2 for c in detail["candidates"])
    local = client.post(ITEM + "/explain?local_only=true").json()["data"]
    assert local["mode"] == "local" and "V1.0" in local["facts"][0]
    action(client, 0, "assign", 422, assignee_id=999999)
    action(client, 0, "assign", assignee_id=3, due_date="2020-01-01")
    action(client, 0, "assign", 409, assignee_id=2)
    assert client.get(ROOT + "?overdue=true").json()["data"]["total"] >= 1
    action(client, 1, "link", 422, comparison_id=1)
    action(client, 1, "close", 409, decision="confirmed", note="缺少对照")
    action(client, 1, "link", comparison_id=2)
    action(client, 2, "comment", note="核对验证集 <script>test</script>")
    action(client, 3, "close", decision="confirmed", note="已对照六项指标")
    action(client, 4, "assign", 409, assignee_id=3)
    detail = client.get(ITEM).json()["data"]
    lineage = client.get("/api/v1/lineage/sample/S003").json()["data"]["impact_rows"]
    assert any(row["experiment_id"] == 1 and row["review_status"] == "closed" for row in lineage)
    assert len(detail["metrics"]) == 6
    assert detail["events"][0]["evidence"]["metrics"] == detail["metrics"]
    archive = client.get("/api/v1/experiments/1/package")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as package:
        manifest = json.loads(package.read("manifest.json"))
        assert manifest["inputs"][0]["sample_count"] == 5
        assert manifest["metric_count"] == 6
        report = package.read("report.html").decode()
        assert "&lt;script&gt;test&lt;/script&gt;" in report
        assert "mAP50" in report and "S003" in report
        assert json.loads(package.read("reviews.json"))[0]["decision"] == "confirmed"
        assert "S003" in package.read("inputs/1-train.csv").decode("utf-8-sig")
        for line in package.read("SHA256SUMS").decode().splitlines():
            digest, path = line.split("  ")
            assert hashlib.sha256(package.read(path)).hexdigest() == digest
    action(client, 4, "reopen", note="补充核验")
    action(client, 5, "close", decision="excluded", note="由复核人记录排除理由")
    assert len(client.get(ITEM).json()["data"]["events"]) == 6


def test_rerun_uses_repaired_snapshot_without_copying_metrics(client, session):
    session.execute(text("""
        INSERT INTO experiment_config(experiment_id, random_seed, code_version) VALUES(1, 42, 'review-test')
        ON DUPLICATE KEY UPDATE random_seed=42, code_version='review-test'
    """))
    session.commit()
    action(client, 0, "assign", assignee_id=3)
    login(client, "bob", "bob123")
    assert client.get(ROOT + "?mine=true").json()["data"]["total"] >= 1
    action(client, 1, "rerun", 403)
    login(client, "alice", "alice123")
    new_id = action(client, 1, "rerun")["comparison_id"]
    action(client, 1, "rerun", 409)
    detail = client.get(f"/api/v1/experiments/{new_id}").json()["data"]
    assert detail["versions"] == [{"version_id": 2, "purpose": "train"}]
    assert detail["config"]["random_seed"] == 42
    assert client.get(f"/api/v1/experiments/{new_id}/metrics").json()["data"] == []
    metric = {"metric_name": "precision", "split": "val", "metric_value": 0.815}
    payload = {"experiment_id": new_id, "metrics": [metric]}
    assert client.post("/api/v1/experiments/metrics", json=payload).status_code == 200
    assert client.post("/api/v1/experiments/metrics", json=payload).status_code == 409
    action(client, 2, "close", 403, decision="confirmed", note="非负责人")
    login(client, "bob", "bob123")
    action(client, 2, "close", decision="confirmed", note="已复核验证集")
    assert client.get(ITEM).json()["data"]["metrics"][0]["delta"] == pytest.approx(0.033)


def test_review_visibility_and_explanation_fallback(client, session, monkeypatch):
    from app.api.v1 import reviews
    monkeypatch.setattr(reviews.settings, "DEEPSEEK_API_KEY", "placeholder")

    def unavailable(*args):
        raise RuntimeError("offline")

    monkeypatch.setattr(reviews, "_call_deepseek_json", unavailable)
    assert client.post(ITEM + "/explain").json()["data"]["mode"] == "fallback"
    login(client, "bob", "bob123")
    session.execute(text("UPDATE project_member SET role='viewer' WHERE project_id=1 AND user_id=3"))
    session.commit()
    action(client, 0, "assign", 403, assignee_id=2)
    session.execute(text("DELETE FROM project_member WHERE project_id=1 AND user_id=3"))
    session.commit()
    assert client.get(ITEM).status_code == 404
    assert client.get(ROOT).json()["data"]["total"] == 0
    assert client.get("/api/v1/experiments/1/package").status_code == 403
