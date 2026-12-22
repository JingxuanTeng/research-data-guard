"""研数盾 pytest 公共配置（实验中心增量）。

要点：
1. **必须在 import app 之前**设置 RDG_DISABLE_SCHEDULER=1，避免 TestClient 未触发 lifespan
   之外的一切调度线程在测试进程内空转（三层保险之一，其余见 main.py 与 backup_schedule.enabled=0）。
2. lab_schema_ready：15_lab_center.sql 未应用时跳过实验中心用例（不 fail）。
3. admin_conn_ready：LAB_ADMIN_DATABASE_URL 未配置时跳过依赖高权连接的用例。
"""
from __future__ import annotations

import os

os.environ.setdefault("RDG_DISABLE_SCHEDULER", "1")  # 必须在 import app 之前

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine

_LAB_TABLES = (
    "lab_view_dataset",
    "lab_hash_demo",
    "lab_ref_parent",
    "lab_ref_child",
    "lab_acl_demo",
    "lab_lock_demo",
    "backup_record",
    "backup_schedule",
)


@pytest.fixture(scope="session")
def lab_schema_ready() -> None:
    """确认 15_lab_center.sql 的 8 张新表均已存在；否则跳过实验中心用例。"""
    with engine.connect() as conn:
        n = conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
                "AND TABLE_NAME IN ('lab_view_dataset','lab_hash_demo','lab_ref_parent','lab_ref_child',"
                "'lab_acl_demo','lab_lock_demo','backup_record','backup_schedule')"
            )
        ).scalar()
    if int(n or 0) != len(_LAB_TABLES):
        pytest.skip("15_lab_center.sql 未应用，跳过实验中心用例")


@pytest.fixture(scope="session")
def admin_conn_ready() -> None:
    """确认高权 DSN（rdg_lab_admin）已配置。"""
    if not (settings.LAB_ADMIN_DATABASE_URL or "").strip():
        pytest.skip("LAB_ADMIN_DATABASE_URL 未配置")
