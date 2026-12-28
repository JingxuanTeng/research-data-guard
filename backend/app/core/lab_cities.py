"""实验中心专用 GeoNames 快照。来源与许可见 app/data/README.md。"""
from __future__ import annotations

import gzip
import hashlib
import logging
from pathlib import Path
import secrets
from threading import RLock

import pymysql
from fastapi import HTTPException

from app.core.lab_db import LabConfigMissing, admin_conn, app_conn

ROW_COUNT = 172_619
SNAPSHOT = Path(__file__).resolve().parents[1] / "data" / "cities1000.tsv.gz"
SHA256 = "e7733e16a013f3940ce557b2098be4fbd32e0313bee8a02587d6986eaa26f007"
CITY_NAMES = {1816670: "北京", 1796236: "上海", 1850147: "东京", 2643743: "伦敦",
              2988507: "巴黎", 5128581: "纽约"}
DEFAULT_CITY = 1816670
LOCK = RLock()

# MEMORY 定长存储。与 sql/15_lab_center.sql 保持一致，不改变 MySQL 全局内存限制。
DDL = """CREATE TABLE lab_hash_demo (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  bucket_key INT UNSIGNED NOT NULL COMMENT 'GeoNames ID',
  payload    CHAR(2) NOT NULL COMMENT '国家或地区代码',
  latitude   DECIMAL(7,5) NOT NULL,
  longitude  DECIMAL(8,5) NOT NULL,
  population INT UNSIGNED NOT NULL,
  PRIMARY KEY (id) USING BTREE,
  KEY idx_lab_hash_key (bucket_key) USING HASH
) ENGINE=MEMORY DEFAULT CHARSET=ascii COMMENT='GeoNames cities1000 · CC BY 4.0'"""


def _data() -> list[bytes]:
    try:
        with gzip.open(SNAPSHOT, "rb") as source:
            raw = source.read()
    except (OSError, EOFError) as exc:
        raise HTTPException(503, "无法读取城市快照，请检查 app/data/cities1000.tsv.gz") from exc
    if hashlib.sha256(raw).hexdigest() != SHA256 or raw.count(b"\n") != ROW_COUNT:
        raise HTTPException(503, "城市快照校验失败，已取消导入")
    return raw.splitlines()


def _populate(cur, table: str, *, replace: bool) -> int:
    # 表名只由本模块提供。数据使用参数绑定，逐块解码以限制峰值内存。
    lines = _data()
    sql = (f"INSERT INTO `{table}` (id,bucket_key,payload,latitude,longitude,population) "
           "VALUES (%s,%s,%s,%s,%s,%s)")
    if replace:
        # 先校验快照，再覆盖演示行。复位只用 DML，不删除或重建业务表。
        sql += (" ON DUPLICATE KEY UPDATE bucket_key=VALUES(bucket_key),payload=VALUES(payload),"
                "latitude=VALUES(latitude),longitude=VALUES(longitude),population=VALUES(population)")
        cur.execute("DELETE FROM lab_hash_demo WHERE id NOT BETWEEN 1 AND %s", (ROW_COUNT,))
    for offset in range(0, len(lines), 3000):
        rows = [(i, *line.decode("ascii").split("\t"))
                for i, line in enumerate(lines[offset:offset + 3000], offset + 1)]
        cur.executemany(sql, rows)
    cur.execute(f"SELECT COUNT(*) AS n, COUNT(DISTINCT bucket_key) AS ids FROM `{table}`")
    stats = cur.fetchone()
    if stats["n"] != ROW_COUNT or stats["ids"] != ROW_COUNT:
        raise HTTPException(503, "城市数据行数或编号唯一性校验失败，请重建 HASH 演示数据")
    return stats["n"]


def _table_identity(cur) -> tuple[str, str]:
    cur.execute(
        "SELECT @@server_uuid AS server_id, DATABASE() AS db_name, ENGINE AS storage_engine "
        "FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='lab_hash_demo'"
    )
    info = cur.fetchone()
    if not info or info["storage_engine"] != "MEMORY":
        raise HTTPException(409, "未找到预期的 MEMORY 实验表，请检查 15_lab_center.sql")
    return info["server_id"], info["db_name"]


def _upgrade_legacy(target: tuple[str, str]) -> int:
    """仅迁移原版空表或原版五行。新表装载、校验成功后才交换名称。"""
    with admin_conn() as conn:
        cur = conn.cursor()
        if _table_identity(cur) != target:
            raise HTTPException(409, "实验管理员连接指向其他数据库，已取消迁移")
        cur.execute("SHOW COLUMNS FROM lab_hash_demo")
        if [(f["Field"], f["Type"]) for f in cur.fetchall()] != [
            ("id", "int unsigned"), ("bucket_key", "varchar(32)"), ("payload", "varchar(128)")
        ]:
            raise HTTPException(409, "旧版实验表字段与预期不符，已取消迁移")
        cur.execute("SELECT id,bucket_key,payload FROM lab_hash_demo ORDER BY id LIMIT 6")
        old = [(r["id"], r["bucket_key"], r["payload"]) for r in cur.fetchall()]
        if old and old != [(i, f"K{i}", f"seed-{ch}") for i, ch in enumerate("ABCDE", 1)]:
            raise HTTPException(409, "检测到自定义旧版实验数据，未覆盖。请先核对 lab_hash_demo。")
        token = secrets.token_hex(6)
        new, previous = "lab_hash_new_" + token, "lab_hash_old_" + token
        cur.execute(DDL.replace("CREATE TABLE lab_hash_demo", f"CREATE TABLE {new}", 1))
        try:
            count = _populate(cur, new, replace=False)
            cur.execute(f"RENAME TABLE lab_hash_demo TO {previous}, {new} TO lab_hash_demo")
        except Exception:
            cur.execute(f"DROP TABLE IF EXISTS {new}")
            raise
        cur.execute(f"DROP TABLE {previous}")
        return count


def seed(*, only_empty: bool = False) -> tuple[int, int]:
    # 独立自动提交连接在迁移前释放旧表的元数据锁。
    with LOCK, app_conn(autocommit=True) as conn:
        cur = conn.cursor()
        target = _table_identity(cur)
        cur.execute("SELECT COUNT(*) AS n FROM lab_hash_demo")
        before = cur.fetchone()["n"]
        cur.execute("SELECT * FROM lab_hash_demo LIMIT 0")
        columns = [field[0] for field in cur.description]
        if columns == ["id", "bucket_key", "payload"]:
            if only_empty and before not in (0, 5):
                return before, before
            return before, _upgrade_legacy(target)
        if columns != ["id", "bucket_key", "payload", "latitude", "longitude", "population"]:
            raise HTTPException(409, "城市实验表结构与预期不符，未写入")
        if only_empty and before:
            return before, before
        return before, _populate(cur, "lab_hash_demo", replace=bool(before))


def initialize() -> None:
    """新安装与数据库重启后从本地装入空 MEMORY 表。实验服务缺失时不阻断主站。"""
    try:
        seed(only_empty=True)
    except (pymysql.MySQLError, LabConfigMissing, HTTPException) as exc:
        logging.getLogger(__name__).warning("城市实验表未初始化，详情请查看实验中心（%s）", type(exc).__name__)
