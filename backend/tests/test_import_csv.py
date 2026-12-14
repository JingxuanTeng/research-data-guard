"""CSV 格式错误应在访问数据集和写入批次之前返回。"""
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app


HEADER = b"sample_no,image_path,label,bbox_json\r\n"


@pytest.fixture
def upload_client(monkeypatch):
    db = Mock()
    db.query.return_value.filter.return_value.first.return_value = None
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: Mock(user_id=1))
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
