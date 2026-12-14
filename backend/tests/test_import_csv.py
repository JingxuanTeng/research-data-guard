"""CSV 上传的文件校验与数据集规则预检。"""
import csv
from datetime import datetime
import io
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.dataset import Dataset, DatasetSchema
from app.models.import_batch import ImportBatch, ImportFile
from app.models.quality_rule import QualityRule


HEADER = b"sample_no,image_path,label,bbox_json\r\n"


@pytest.fixture
def upload_client(monkeypatch):
    db = Mock()
    db.query.return_value.filter.return_value.first.return_value = None
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: Mock(user_id=1, role="admin"))
    with TestClient(app) as client:
        yield client, db


@pytest.mark.parametrize(
    ("content", "detail"),
    [
        (HEADER + b"s1,\xff,car,[]\r\n", "CSV 文件须使用 UTF-8 编码"),
        (HEADER + b"s1,img.png,car\r\n", "第 1 条数据的列数与表头不一致"),
        (HEADER + b"s1,img.png,car,[]\r\ns2,img.png,car,[],extra\r\n", "第 2 条数据的列数与表头不一致"),
        (HEADER + b's1,"img.png,car,[]\r\n', "CSV 格式错误，请检查引号和分隔符"),
        (b"sample_no,image_path,label\r\n", "表头不匹配"),
    ],
)
def test_invalid_csv_returns_actionable_error(upload_client, content, detail):
    client, db = upload_client
    response = client.post("/api/v1/imports/1/upload", files={"file": ("samples.csv", content, "text/csv")})

    assert response.status_code == 422
    assert detail in response.json()["detail"]
    db.query.assert_not_called()


def test_csv_accepts_bom_quoted_commas_and_empty_fields(upload_client):
    client, db = upload_client
    content = b'\xef\xbb\xbf' + HEADER + b's1,"image,1.png",,"[1,2,3,4]"\r\n'
    response = client.post("/api/v1/imports/1/upload", files={"file": ("samples.csv", content, "text/csv")})

    assert response.status_code == 404
    assert response.json()["detail"] == "数据集不存在"
    db.query.assert_called_once()


@pytest.mark.parametrize("with_rules", [True, False])
def test_csv_precheck_respects_image_and_bbox_rules(upload_client, with_rules):
    client, db = upload_client
    rules = [
        QualityRule(rule_id=1, rule_type="required", field_name="image_path", severity="high"),
        QualityRule(rule_id=2, rule_type="format", field_name="image_path", severity="medium"),
        QualityRule(rule_id=3, rule_type="format", field_name="bbox_json", severity="low",
                    params='{"type":"json","keys":["x","y","w","h"]}'),
    ] if with_rules else []
    queries = {model: Mock() for model in (Dataset, Dataset.project_id, DatasetSchema, QualityRule, ImportFile)}
    queries[Dataset].filter.return_value.first.return_value = Mock(dataset_id=1)
    queries[Dataset.project_id].filter.return_value.first.return_value = (1,)
    queries[DatasetSchema].filter.return_value.all.return_value = []
    queries[QualityRule].filter.return_value.all.return_value = rules
    queries[ImportFile].filter.return_value.first.return_value = None
    db.query.side_effect = queries.__getitem__

    def add(item):
        if isinstance(item, ImportBatch):
            item.batch_id = 1
            item.created_at = datetime(2026, 1, 1)

    db.add.side_effect = add
    content = io.StringIO(newline="")
    content.write(HEADER.decode())
    csv.writer(content).writerows([
        ("s1", "one.PNG", "car", '{"x":1,"y":2,"w":3,"h":4}'),
        ("s2", "", "car", ""),
        ("s3", "three.txt", "car", '{"x":1,"y":2,"w":3}'),
        ("s4", "four.jpg", "car", "[]"),
        ("s5", "five.webp", "car", '{"x":NaN,"y":2,"w":3,"h":4}'),
        ("s6", "six.jpeg", "car", '{"x":1'),
    ])
    response = client.post(
        "/api/v1/imports/1/upload", files={"file": ("samples.csv", content.getvalue().encode(), "text/csv")},
    )

    assert response.status_code == 200
    precheck = response.json()["data"]["precheck"]
    assert precheck["valid"] is (not with_rules)
    assert precheck["total_rows"] == 6
    issues = [(issue["sample_no"], issue["rule_id"], issue["detail"]) for issue in precheck["issues"]]
    assert issues == ([
        ("s2", 1, "第2行: image_path必填但为空"),
        ("s3", 2, "第3行: image_path 的文件后缀不是支持的图片格式"),
        ("s3", 3, "第3行: bbox_json 缺少字段：h"),
        ("s4", 3, "第4行: bbox_json 必须是 JSON 对象"),
        ("s5", 3, "第5行: bbox_json 不是合法的 JSON"),
        ("s6", 3, "第6行: bbox_json 不是合法的 JSON"),
    ] if with_rules else [])
    db.commit.assert_called_once()
