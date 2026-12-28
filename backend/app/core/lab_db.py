"""数据库实验中心：连接与工具底座。

设计要点（见 docs/ARCH-lab-2026-12-22.md §2）：
- 实验中心**不使用** SQLAlchemy 连接池：恢复会 DROP/CREATE 全库对象，池内旧连接不可复用；
  完整性/触发器演示需要显式事务与 ROLLBACK；并发演示需要线程各自独立连接。
- 所有连接按能力分档：
    app_conn    → DATABASE_URL（rdg_app，读/演示/过程调用/并发）
    admin_conn  → LAB_ADMIN_DATABASE_URL（rdg_lab_admin，DDL/SHOW CREATE/GRANT/恢复）
    backup_conn → BACKUP_DATABASE_URL（rdg_backup，用于 mysqldump 和同库例程定义只读查询）
    demo_conn   → LAB_DEMO_DATABASE_URL（rdg_lab_demo，1142 演示）
- 任何 DSN 缺失 → LabConfigMissing（调用方转为 503 + 中文原因），绝不影响其余能力。
- 口令/DSN 绝不进入日志、响应、审计：所有输出前经 redact()。
"""
from __future__ import annotations

import re
import shutil
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import pymysql
from sqlalchemy.engine.url import URL, make_url

from app.core.config import settings

# app/core/lab_db.py → app → backend → 仓库根
REPO_ROOT = Path(__file__).resolve().parents[3]
MYSQL80_BIN = Path(r"C:/Program Files/MySQL/MySQL Server 8.0/bin")


class LabConfigMissing(RuntimeError):
    """实验中心依赖的配置（DSN）缺失。"""

    def __init__(self, attr: str, label: str = "") -> None:
        self.attr = attr
        self.label = label or attr
        super().__init__(f"未配置 {attr}，该功能不可用（请在 backend/.env 配置后重启后端）")


def backup_dir_path() -> Path:
    """备份目录：绝对路径原样，相对路径挂仓库根。"""
    p = Path(settings.BACKUP_DIR or "backups")
    return p if p.is_absolute() else (REPO_ROOT / p)


def _url(attr: str) -> URL:
    raw = (getattr(settings, attr, "") or "").strip()
    if not raw:
        raise LabConfigMissing(attr)
    return make_url(raw)


def conn_params(attr: str, use_database: bool = True) -> dict:
    """解析 DSN 为子进程/直连所需的主机、端口、账号、口令、库名（口令已 URL 解码）。

    use_database=False 时不带默认库：rdg_lab_demo 初始仅 USAGE，带默认库会在握手阶段
    报 1044（无法演示 1142），改为不带库 + 全限定表名 `research_data_guard.lab_acl_demo`。
    """
    u = _url(attr)
    return {
        "host": u.host or "127.0.0.1",
        "port": int(u.port or 3306),
        "user": u.username or "",
        "password": u.password or "",
        "database": (u.database or "research_data_guard") if use_database else None,
        "unix_socket": u.query.get("unix_socket") or None,
    }


@contextmanager
def raw_conn(attr: str, autocommit: bool = False, use_database: bool = True) -> Iterator[pymysql.connections.Connection]:
    """按 DSN 打开一次性 pymysql 直连（DictCursor），退出必关闭。"""
    p = conn_params(attr, use_database=use_database)
    kw: dict = {
        "user": p["user"],
        "password": p["password"],
        "database": p["database"],
        "charset": "utf8mb4",
        "autocommit": autocommit,
        "cursorclass": pymysql.cursors.DictCursor,
        "connect_timeout": 8,
        "read_timeout": 60,
        "write_timeout": 60,
    }
    if p.get("unix_socket"):
        kw["unix_socket"] = p["unix_socket"]
    else:
        kw["host"] = p["host"]
        kw["port"] = p["port"]
    conn = pymysql.connect(**kw)
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 关闭异常不影响主流程
            pass


def app_conn(autocommit: bool = False):
    return raw_conn("DATABASE_URL", autocommit=autocommit)


def admin_conn(autocommit: bool = False):
    return raw_conn("LAB_ADMIN_DATABASE_URL", autocommit=autocommit)


def backup_conn(autocommit: bool = False):
    return raw_conn("BACKUP_DATABASE_URL", autocommit=autocommit)


def demo_conn(autocommit: bool = False):
    """rdg_lab_demo 连接：不带默认库（初始仅 USAGE，带库会 1044）；探测 SQL 用全限定表名。"""
    return raw_conn("LAB_DEMO_DATABASE_URL", autocommit=autocommit, use_database=False)


# ------------------------------------------------------------
# 客户端工具探测（mysqldump.exe / mysql.exe）
# ------------------------------------------------------------
@dataclass(frozen=True)
class ToolInfo:
    path: str | None
    source: str  # "configured" | "PATH" | "MySQL_8.0_BIN" | "missing"


def find_tool(configured: str, exe: str) -> ToolInfo:
    """探测可执行文件：配置路径 → PATH → MySQL 8.0 默认安装目录。"""
    if configured and Path(configured).is_file():
        return ToolInfo(str(Path(configured)), "configured")
    w = shutil.which(exe) or shutil.which(exe + ".exe")
    if w:
        return ToolInfo(w, "PATH")
    cand = MYSQL80_BIN / (exe + ".exe")
    if cand.is_file():
        return ToolInfo(str(cand), "MySQL_8.0_BIN")
    return ToolInfo(None, "missing")


# ------------------------------------------------------------
# errno → SQLSTATE 映射（pymysql 不暴露 SQLSTATE，标注来源）
# ------------------------------------------------------------
_SQLSTATE_MAP: dict[int, str] = {
    1062: "23000",  # 主键/唯一键冲突
    1048: "23000",  # 列非空
    1452: "23000",  # 外键不存在
    3819: "HY000",  # CHECK 违反
    1644: "45000",  # SIGNAL SQLSTATE '45000'
    1142: "42000",  # 命令被拒（无权限）
    1227: "42000",  # 需要特权
    1141: "42000",  # REVOKE 不存在的授权
    3572: "HY000",  # NOWAIT 抢锁失败
}


def sqlstate_of(errno: int) -> str:
    return _SQLSTATE_MAP.get(int(errno or 0), "HY000")


# ------------------------------------------------------------
# 敏感信息脱敏（写日志/错误/审计前调用）
# ------------------------------------------------------------
_REDACT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"mysql(?:\+\w+)?://\S+"), "<dsn>"),
    (re.compile(r"(?i)password\s*=\s*\S+"), "password=<redacted>"),
    (re.compile(r"(?i)MYSQL_PWD\s*=\s*\S+"), "MYSQL_PWD=<redacted>"),
    (re.compile(r"(?i)IDENTIFIED\s+(?:WITH\s+\w+\s+)?BY\s+'[^']*'"), "IDENTIFIED BY '<redacted>'"),
    (re.compile(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}"), "<bcrypt>"),
]


def redact(text: str) -> str:
    """剔除文本中的 DSN / 口令 / bcrypt 哈希。"""
    if not text:
        return ""
    out = str(text)
    for pat, repl in _REDACT_PATTERNS:
        out = pat.sub(repl, out)
    return out


# ------------------------------------------------------------
# 进程内单飞锁与维护标志（单实例假设：uvicorn --workers 1）
# ------------------------------------------------------------
BACKUP_LOCK = threading.Lock()       # 手动/调度备份单飞：acquire(False) 失败 → 409
RESTORE_LOCK = threading.Lock()      # 恢复单飞
CONCURRENCY_LOCK = threading.Lock()  # 并发演示单飞
maintenance = threading.Event()      # 恢复期间置位：其他实验写端点 409
