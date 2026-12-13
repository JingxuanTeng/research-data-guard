"""单元测试：密码哈希、JWT、角色等级。不依赖数据库。"""
import pytest
from jose import jwt

from app.core.security import hash_password, verify_password, create_access_token, decode_access_token
from app.core.permissions import ROLE_RANK
from app.core.config import settings


def test_password_hash_roundtrip():
    hashed = hash_password("admin")
    assert hashed.startswith("$2b$")
    assert len(hashed) == 60
    assert verify_password("admin", hashed)
    assert not verify_password("wrong", hashed)


def test_password_hash_is_salted():
    assert hash_password("same") != hash_password("same")


def test_verify_handles_garbage():
    assert verify_password("x", "not-a-hash") is False


def test_jwt_roundtrip():
    token = create_access_token({"sub": "1", "username": "admin"})
    payload = decode_access_token(token)
    assert payload["sub"] == "1"
    assert payload["username"] == "admin"
    assert "exp" in payload


def test_jwt_rejects_tampered_token():
    token = create_access_token({"sub": "1"})
    bad = token[:-4] + "abcd"
    assert decode_access_token(bad) is None


def test_jwt_rejects_other_secret():
    other = jwt.encode({"sub": "1"}, "another-secret", algorithm="HS256")
    assert decode_access_token(other) is None


def test_role_rank_order():
    assert ROLE_RANK["viewer"] < ROLE_RANK["reviewer"] < ROLE_RANK["editor"] < ROLE_RANK["owner"]


def test_settings_have_secret_key():
    assert settings.SECRET_KEY and len(settings.SECRET_KEY) > 8
