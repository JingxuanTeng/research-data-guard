"""数据库实验中心业务服务（docs/ARCH-lab-2026-12-22.md §3/§4）。

约定：
- 所有 SQL 只使用常量或白名单标识符 + 参数绑定（pymysql `%s`），不接受前端 SQL 文本。
- 读/演示/并发用 rdg_app（app_conn）；DDL / SHOW CREATE VIEW / 触发器 / 账号 / GRANT / 恢复用
  rdg_lab_admin（admin_conn）；1142 演示用 rdg_lab_demo（demo_conn）；mysqldump 用 rdg_backup。
- 审计统一 `write_audit`（db Session）；detail 为 JSON 摘要，不含口令/哈希/DSN。
- 写演示表全部只落在 lab_* / backup_* / sys_user.password。
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any

import pymysql
from fastapi import HTTPException
from sqlalchemy import text

from app.core import lab_cities, lab_db
from app.core.config import settings
from app.core.database import SessionLocal, readonly_engine
from app.core.lab_db import (
    BACKUP_LOCK,
    CONCURRENCY_LOCK,
    RESTORE_LOCK,
    LabConfigMissing,
    admin_conn,
    app_conn,
    backup_conn,
    backup_dir_path,
    demo_conn,
    find_tool,
    maintenance,
    redact,
    sqlstate_of,
)
from app.models.audit_log import AuditLog

logger = logging.getLogger("rdg.lab")

# ============================================================
# 0. 常量（对象清单 / 种子 / 白名单）
# ============================================================
BUSINESS_TABLES: tuple[str, ...] = (
    "audit_log", "audit_log_archive", "dataset", "dataset_schema", "dataset_version",
    "experiment", "experiment_config", "experiment_metric", "experiment_version",
    "import_batch", "import_file", "project", "project_member", "quality_check_run",
    "quality_issue", "quality_rule", "repair_record", "sample_record",
    "sample_record_hist", "sys_user",
)
LAB_TABLES: tuple[str, ...] = (
    "lab_view_dataset", "lab_hash_demo", "lab_ref_parent", "lab_ref_child",
    "lab_acl_demo", "lab_lock_demo", "backup_record", "backup_schedule",
)

LAB_VIEW_NAME = "v_lab_dataset_basic"
ENSURE_VIEW_DDL = (
    "CREATE OR REPLACE VIEW v_lab_dataset_basic AS "
    "SELECT id, dataset_code, name, description FROM lab_view_dataset"
)
QUERY_VIEW_SQL = (
    "SELECT id, dataset_code, name, description FROM v_lab_dataset_basic ORDER BY id LIMIT 50"
)
LAB_VIEW_META: dict[str, dict] = {
    "source_script": "15_lab_center.sql",
    "summary": "实验可更新视图：单表纯投影，UPDATE 等价于写基表 lab_view_dataset",
    "updatable": True,
}

# 13 个业务视图（来源脚本为 01~13 实际 grep 结果）
VIEW_META: dict[str, dict] = {
    "v_experiment_compare": {"source_script": "03_view.sql", "summary": "实验指标对比（同指标/划分，A/B 差值与变化率）", "updatable": False},
    "v_experiment_overview": {"source_script": "11_immutability_and_ai_readonly.sql", "summary": "实验总览（项目/版本/指标）", "updatable": False},
    "v_impact_sample": {"source_script": "13_sprint_enhance.sql", "summary": "异常样本 → 版本 → 实验影响链", "updatable": False},
    "v_lineage_edge": {"source_script": "03_view.sql", "summary": "数据血缘边（来源对象 → 目标对象）", "updatable": False},
    "v_project_overview": {"source_script": "07_enhance.sql", "summary": "项目总览（数据集/版本/实验计数）", "updatable": False},
    "v_quality_dashboard": {"source_script": "07_enhance.sql", "summary": "质检看板：版本 × 异常分布与异常率", "updatable": False},
    "v_quality_score": {"source_script": "13_sprint_enhance.sql", "summary": "版本质检得分（最新一次检查）", "updatable": False},
    "v_quality_summary": {"source_script": "11_immutability_and_ai_readonly.sql", "summary": "质检汇总（按规则 × 严重级别）", "updatable": False},
    "v_repair_overview": {"source_script": "13_sprint_enhance.sql", "summary": "修复记录总览（问题 → 版本）", "updatable": False},
    "v_sample_overview": {"source_script": "11_immutability_and_ai_readonly.sql", "summary": "样本总览（项目/数据集/版本/样本）", "updatable": False},
    "v_version_metric_trend": {"source_script": "07_enhance.sql", "summary": "版本指标趋势", "updatable": False},
    "v_version_overview": {"source_script": "11_immutability_and_ai_readonly.sql", "summary": "版本总览（样本/异常/实验计数）", "updatable": False},
    "v_version_summary": {"source_script": "03_view.sql", "summary": "版本汇总（样本数 / 已发布状态）", "updatable": False},
}
ALLOWED_VIEWS: frozenset[str] = frozenset(VIEW_META) | {LAB_VIEW_NAME}

# 种子（与 15_lab_center.sql 逐字一致；复原/复位唯一来源）
VIEW_SEED: dict[int, tuple[str, str, str]] = {
    1: ("L-001", "障碍物标注集·视图副本", "种子描述：单表纯投影视图，可直接 UPDATE"),
    2: ("L-002", "缺陷检测集·视图副本", "种子描述：更新视图等价于更新基表"),
    3: ("L-003", "语义分割集·视图副本", "种子描述：一键复原回到本行文本"),
}
REF_PARENT_SEED: list[tuple[int, str]] = [(1, "L-001"), (2, "L-002"), (3, "L-003")]
REF_CHILD_SEED: list[tuple[int, int]] = [(1, 1), (2, 2)]
ACL_SEED: list[tuple[int, str, str]] = [
    (1, "授权演示行A", "未授权时 rdg_lab_demo 读取返回 1142"),
    (2, "授权演示行B", "GRANT 后应读到 2 行"),
]
LOCK_SEED: list[tuple[int, str, int]] = [(1, "account-A", 100), (2, "account-B", 100)]

IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]{0,63}$")

# 索引来源分类（仅按索引名，ARCH §3.4）
SOURCE_LABELS = {
    "inline_pk": "建表内联·主键",
    "inline_uk": "建表内联·唯一约束",
    "explicit_idx": "事后 CREATE INDEX（02/07/13）",
    "inline_fk": "外键自动索引",
}


def _index_source(idx: str) -> str:
    if idx == "PRIMARY":
        return "inline_pk"
    if idx.startswith("uk_"):
        return "inline_uk"
    if idx.startswith("idx_"):
        return "explicit_idx"
    return "inline_fk"


# 完整性用例（5 条，全部在事务内执行并 ROLLBACK）
CASE_META: dict[str, dict] = {
    "pk_dup": {
        "title": "实体完整性·主键冲突（lab 表）", "group": "lab",
        "sql": "INSERT INTO lab_ref_parent (pid, name) VALUES (1, 'dup-pk')",
        "expect_errno": 1062, "tables": ("lab_ref_parent", "lab_ref_child"),
    },
    "uk_dup": {
        "title": "实体完整性·唯一键冲突（lab 表）", "group": "lab",
        "sql": "INSERT INTO lab_ref_parent (pid, name) VALUES (99, 'L-001')",
        "expect_errno": 1062, "tables": ("lab_ref_parent", "lab_ref_child"),
    },
    "fk_missing": {
        "title": "参照完整性·外键父行不存在（lab 表）", "group": "lab",
        "sql": "INSERT INTO lab_ref_child (cid, pid) VALUES (999, 42)",
        "expect_errno": 1452, "tables": ("lab_ref_parent", "lab_ref_child"),
    },
    "biz_pk_dup": {
        "title": "实体完整性·真实业务表 dataset_version 主键冲突", "group": "biz",
        "sql": "INSERT INTO dataset_version (version_id, dataset_id, version_no, status, created_by) VALUES (1, 1, 'V9.9', 'draft', 1)",
        "expect_errno": 1062, "tables": ("dataset_version", "sample_record"),
    },
    "biz_fk_missing": {
        "title": "参照完整性·真实业务表 sample_record 外键 fk_sample_ver 不存在", "group": "biz",
        "sql": "INSERT INTO sample_record (version_id, sample_no, label) VALUES (999999, 'X1', 'car')",
        "expect_errno": 1452, "tables": ("dataset_version", "sample_record"),
    },
}

# 过程/函数安全调用白名单（只读；仅限 3 函数 + 2 只读对比过程）
ROUTINE_WHITELIST: dict[str, dict] = {
    "fn_quality_score": {"kind": "function", "params": ["p_version_id"], "expect": "fn_quality_score({draft_vid}) = 80.00"},
    "fn_issue_rate": {"kind": "function", "params": ["p_version_id"], "expect": "fn_issue_rate({draft_vid}) = 20.00"},
    "fn_version_root": {"kind": "function", "params": ["p_version_id"], "expect": "fn_version_root({draft_vid}) = 1"},
    "sp_version_diff": {"kind": "procedure", "params": ["p_a_version_id", "p_b_version_id"], "expect": "sp_version_diff(1,2) → 1 行 changed/S003"},
    "sp_compare_experiment": {"kind": "procedure", "params": ["p_exp_a_id", "p_exp_b_id"], "expect": "sp_compare_experiment(1,2) → 6 行"},
}


def _format_routine_expect(name: str, draft_vid: int | None) -> str:
    wl = ROUTINE_WHITELIST.get(name)
    if not wl:
        return ""
    tmpl = wl["expect"]
    return tmpl.format(draft_vid=draft_vid if draft_vid is not None else "V1.2") if "{draft_vid}" in tmpl else tmpl


def _resolve_draft_version_id(cur: Any) -> int | None:
    """动态解析演示草稿版本 V1.2 的 version_id（兼容全新建库自增 ID 非 17 的场景）。"""
    cur.execute(
        "SELECT version_id FROM dataset_version "
        " WHERE dataset_id = 1 AND version_no = 'V1.2' AND status = 'draft' "
        " ORDER BY version_id LIMIT 1"
    )
    row = cur.fetchone()
    if row:
        return int(row["version_id"])
    cur.execute(
        "SELECT version_id FROM dataset_version "
        " WHERE dataset_id = 1 AND status = 'draft' "
        " ORDER BY version_id LIMIT 1"
    )
    row = cur.fetchone()
    return int(row["version_id"]) if row else None
WRITE_ROUTINES: frozenset[str] = frozenset({
    "sp_publish_version", "sp_create_version_from_batch", "sp_run_quality_check",
    "sp_restore_version", "sp_archive_audit", "sp_archive_audit_job",
})
ALL_ROUTINE_NAMES = frozenset(ROUTINE_WHITELIST) | WRITE_ROUTINES

# 23 个触发器（来源脚本为 01~14 实际 grep 结果）
TRIGGER_META: dict[str, dict] = {
    "trg_audit_before_delete": {"table": "audit_log", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "审计日志禁止删除"},
    "trg_audit_before_update": {"table": "audit_log", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "审计日志禁止篡改"},
    "trg_version_before_delete": {"table": "dataset_version", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "已发布/归档版本禁止删除"},
    "trg_version_before_update": {"table": "dataset_version", "source_script": "13_sprint_enhance.sql", "summary": "已发布或已归档版本关键元信息不可篡改（1644）"},
    "trg_experiment_after_insert": {"table": "experiment", "source_script": "05_trigger.sql", "summary": "新建实验写入审计/血缘记录"},
    "trg_qcr_after_insert": {"table": "quality_check_run", "source_script": "13_sprint_enhance.sql", "summary": "质检运行后回写版本得分/计数"},
    "trg_issue_after_delete": {"table": "quality_issue", "source_script": "05_trigger.sql", "summary": "异常删除后维护版本未解决计数"},
    "trg_issue_after_insert": {"table": "quality_issue", "source_script": "05_trigger.sql", "summary": "异常新增后累加版本未解决计数"},
    "trg_issue_after_update": {"table": "quality_issue", "source_script": "05_trigger.sql", "summary": "异常状态变更后维护版本未解决计数"},
    "trg_issue_before_delete": {"table": "quality_issue", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "未解决异常禁止删除"},
    "trg_issue_before_insert": {"table": "quality_issue", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "异常插入前校验"},
    "trg_issue_before_update": {"table": "quality_issue", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "异常关键字段变更保护"},
    "trg_repair_after_insert": {"table": "repair_record", "source_script": "05_trigger.sql", "summary": "修复记录写入后同步问题状态/血缘"},
    "trg_repair_before_delete": {"table": "repair_record", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "修复记录禁止删除"},
    "trg_repair_before_update": {"table": "repair_record", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "修复记录禁止篡改"},
    "trg_sample_after_delete": {"table": "sample_record", "source_script": "07_enhance.sql", "summary": "样本删除后维护版本样本计数"},
    "trg_sample_after_insert": {"table": "sample_record", "source_script": "07_enhance.sql", "summary": "样本新增后维护版本样本计数"},
    "trg_sample_after_update": {"table": "sample_record", "source_script": "07_enhance.sql", "summary": "样本更新后维护版本计数"},
    "trg_sample_before_delete": {"table": "sample_record", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "已发布版本样本禁止删除"},
    "trg_sample_before_insert": {"table": "sample_record", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "样本插入前校验版本与样本号"},
    "trg_sample_before_update": {"table": "sample_record", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "已发布版本样本禁止篡改"},
    "trg_hist_before_delete": {"table": "sample_record_hist", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "样本历史禁止删除"},
    "trg_hist_before_update": {"table": "sample_record_hist", "source_script": "11_immutability_and_ai_readonly.sql", "summary": "样本历史禁止篡改"},
}

# ACL 账号白名单（mysql.user 仅 6 名 rdg_*）
ACCOUNT_WHITELIST: frozenset[str] = frozenset({
    "rdg_app", "rdg_ro", "rdg_ai_ro", "rdg_backup", "rdg_lab_admin", "rdg_lab_demo",
})
ACCOUNT_GROUP = {
    "rdg_app": "business", "rdg_ro": "business", "rdg_ai_ro": "business",
    "rdg_backup": "lab", "rdg_lab_admin": "lab", "rdg_lab_demo": "lab",
}
ACCOUNT_REMARK = {
    "rdg_app": "应用运行账号：库级 SELECT/INSERT/UPDATE/DELETE/EXECUTE（无 DDL / GRANT）",
    "rdg_ro": "只读账号：库级 SELECT + 4 个 EXECUTE（受实验中心授权演示隔离，不参与）",
    "rdg_ai_ro": "AI 只读账号：28 项表/视图 SELECT 白名单（不含 sys_user）",
    "rdg_backup": "备份账号：SELECT/SHOW VIEW/TRIGGER/EVENT + 全局 SHOW_ROUTINE（mysqldump --routines 必需）",
    "rdg_lab_admin": "实验中心专用高权账号：库级 ALL + GRANT OPTION + SELECT ON mysql.*（无全局 SUPER）",
    "rdg_lab_demo": "ACL 演示被授权方：初始仅 USAGE（1142 基线）",
}
ACCOUNT_ORDER = ["rdg_app", "rdg_ro", "rdg_ai_ro", "rdg_backup", "rdg_lab_admin", "rdg_lab_demo"]

GRANT_STATEMENT = "GRANT SELECT ON research_data_guard.lab_acl_demo TO 'rdg_lab_demo'@'localhost'"
REVOKE_STATEMENT = "REVOKE SELECT ON research_data_guard.lab_acl_demo FROM 'rdg_lab_demo'@'localhost'"

# 恢复后必须补授的例程级权限：mysqldump 的 `DROP PROCEDURE/FUNCTION IF EXISTS` 会连带清除
# mysql.procs_priv 中该例程上的授权（MySQL 8 实测：DROP 后 procs_priv 行数 1 → 0），
# 导致 08_admin.sql 授予 rdg_ro@localhost 的 4 条 EXECUTE 在整库恢复后丢失（F3 基线被破坏）。
# 故恢复导入成功后按 08_admin.sql 原样幂等重授（GRANT 幂等，rdg_lab_admin 具库级 GRANT OPTION 可执行）。
# 注：rdg_app 的 EXECUTE 是库级授权（GRANT EXECUTE ON research_data_guard.*），不受影响；
#     rdg_ro@'%' 在 08_admin.sql 中本无例程级授权，不涉及。
RESTORE_ROUTINE_REGRANTS: tuple[str, ...] = (
    "GRANT EXECUTE ON FUNCTION research_data_guard.fn_issue_rate TO 'rdg_ro'@'localhost'",
    "GRANT EXECUTE ON FUNCTION research_data_guard.fn_version_root TO 'rdg_ro'@'localhost'",
    "GRANT EXECUTE ON PROCEDURE research_data_guard.sp_version_diff TO 'rdg_ro'@'localhost'",
    "GRANT EXECUTE ON PROCEDURE research_data_guard.sp_compare_experiment TO 'rdg_ro'@'localhost'",
)

# SQL 原文与预期（P1-1 catalog；与 01~15 脚本字面一致）
LAB_CATALOG: list[dict] = [
    {"tab": "a", "id": "a_view_create", "title": "创建可更新视图", "sql_file": "15_lab_center.sql",
     "snippet": "CREATE OR REPLACE VIEW v_lab_dataset_basic AS\nSELECT id, dataset_code, name, description\n  FROM lab_view_dataset;",
     "expect_errno": 0, "expect_msg": "Query OK；视图清单 14 行含 v_lab_dataset_basic", "note": "单表纯投影视图可更新：写视图即写基表"},
    {"tab": "a", "id": "a_view_query", "title": "查询视图", "sql_file": "15_lab_center.sql",
     "snippet": "SELECT id, dataset_code, name, description FROM v_lab_dataset_basic ORDER BY id LIMIT 50",
     "expect_errno": 0, "expect_msg": "3 行：L-001 / L-002 / L-003", "note": "对比基表 lab_view_dataset 3 行"},
    {"tab": "a", "id": "a_view_update", "title": "更新视图（可更新视图 = 写基表）", "sql_file": "15_lab_center.sql",
     "snippet": "UPDATE v_lab_dataset_basic SET description = %s WHERE id = %s",
     "expect_errno": 0, "expect_msg": "affected_rows=1；视图与基表同行同时变化", "note": "参数化，只接受 description 字段"},
    {"tab": "b", "id": "b_unique_idx", "title": "创建唯一索引（代表）", "sql_file": "01_schema.sql",
     "snippet": "UNIQUE KEY uk_sample_no (version_id, sample_no)",
     "expect_errno": 0, "expect_msg": "uk_* 唯一索引共 9 个（唯一索引合计 29 = 20 PRIMARY + 9 uk_*）", "note": "建表内联 UNIQUE KEY"},
    {"tab": "b", "id": "b_comp_idx", "title": "创建复合索引（代表）", "sql_file": "02_index.sql",
     "snippet": "CREATE INDEX idx_issue_dashboard ON quality_issue (version_id, status, severity)",
     "expect_errno": 0, "expect_msg": "复合索引共 21 个；显式 idx_* 18 个", "note": "列序见 information_schema.STATISTICS"},
    {"tab": "b", "id": "b_hash_idx", "title": "HASH 索引（MEMORY 表）", "sql_file": "15_lab_center.sql",
     "snippet": lab_cities.DDL + ";",
     "expect_errno": 0, "expect_msg": "index_type='HASH'（全库恰 1 条）；SHOW INDEX.Index_type=HASH", "note": "MySQL 仅 MEMORY/NDB 支持显式 HASH；只支持等值查询"},
    {"tab": "c", "id": "c_pk_dup", "title": "实体完整性·主键重复", "sql_file": "15_lab_center.sql",
     "snippet": "INSERT INTO lab_ref_parent (pid, name) VALUES (1, 'dup-pk')",
     "expect_errno": 1062, "expect_msg": "Duplicate entry '1' for key 'lab_ref_parent.PRIMARY'", "note": "事务内执行后 ROLLBACK，行数不变"},
    {"tab": "c", "id": "c_uk_dup", "title": "实体完整性·唯一键重复", "sql_file": "15_lab_center.sql",
     "snippet": "INSERT INTO lab_ref_parent (pid, name) VALUES (99, 'L-001')",
     "expect_errno": 1062, "expect_msg": "Duplicate entry 'L-001' for key 'lab_ref_parent.uk_lab_ref_name'", "note": "唯一键 uk_lab_ref_name"},
    {"tab": "c", "id": "c_fk_missing", "title": "参照完整性·外键无父行", "sql_file": "15_lab_center.sql",
     "snippet": "INSERT INTO lab_ref_child (cid, pid) VALUES (999, 42)",
     "expect_errno": 1452, "expect_msg": "Cannot add or update a child row: a foreign key constraint fails (... CONSTRAINT `fk_lab_child_parent` ...)", "note": "子表外键必须引用已有父行"},
    {"tab": "c", "id": "c_biz_pk_dup", "title": "真实业务表·dataset_version 主键重复", "sql_file": "01_schema.sql",
     "snippet": "INSERT INTO dataset_version (version_id, dataset_id, version_no, status, created_by) VALUES (1, 1, 'V9.9', 'draft', 1)",
     "expect_errno": 1062, "expect_msg": "Duplicate entry '1' for key 'dataset_version.PRIMARY'", "note": "P1-3 对照；事务回滚不改业务数据"},
    {"tab": "c", "id": "c_biz_fk_missing", "title": "真实业务表·sample_record 外键不存在", "sql_file": "01_schema.sql",
     "snippet": "INSERT INTO sample_record (version_id, sample_no, label) VALUES (999999, 'X1', 'car')",
     "expect_errno": 1452, "expect_msg": "Cannot add or update a child row: a foreign key constraint fails (... CONSTRAINT `fk_sample_ver` ...)", "note": "P1-3 对照；version_id=999999 不存在"},
    {"tab": "d", "id": "d_fn_quality_score", "title": "函数调用·质检分数", "sql_file": "13_sprint_enhance.sql",
     "snippet": "SELECT fn_quality_score(17) AS result",
     "expect_errno": 0, "expect_msg": "80.00", "note": "白名单：3 函数 + sp_version_diff / sp_compare_experiment"},
    {"tab": "d", "id": "d_sp_version_diff", "title": "过程调用·版本差异", "sql_file": "13_sprint_enhance.sql",
     "snippet": "CALL sp_version_diff(1, 2)",
     "expect_errno": 0, "expect_msg": "1 行：changed / S003 / label_a NULL → label_b bicycle", "note": "只读对比过程"},
    {"tab": "d", "id": "d_trg_version", "title": "触发器·已发布版本防篡改", "sql_file": "13_sprint_enhance.sql",
     "snippet": "UPDATE dataset_version SET version_no = 'V9.9' WHERE version_id = 1",
     "expect_errno": 1644, "expect_msg": "已发布或已归档版本的关键元信息不可篡改", "note": "trg_version_before_update；事务内执行后 ROLLBACK"},
    {"tab": "e", "id": "e_mysqldump", "title": "客户端工具备份（mysqldump）", "sql_file": "backend/sql/backup_db.ps1",
     "snippet": "mysqldump -h 127.0.0.1 -P 3306 -u rdg_backup -p --default-character-set=utf8mb4 --single-transaction --routines --triggers --events --no-tablespaces research_data_guard > backups\\rdg_backup_YYYYMMDD_HHMMSS.sql",
     "expect_errno": 0, "expect_msg": "生成 .sql 备份文件（>100 KB）", "note": "与 backup_db.ps1 一致；本处补 --no-tablespaces 以便最小权限账号可用"},
    {"tab": "e", "id": "e_restore", "title": "客户端工具恢复（mysql）", "sql_file": "15_lab_center.sql",
     "snippet": "mysql -h 127.0.0.1 -P 3306 -u rdg_lab_admin -p research_data_guard < backups\\research_data_guard_YYYYMMDD_HHMMSS.sql",
     "expect_errno": 0, "expect_msg": "20 张业务表齐全、基线 6 项守恒", "note": "系统内恢复先做 pre_restore 快照并剥离 DEFINER；需手输 RESTORE"},
    {"tab": "f", "id": "f_grant", "title": "自主存取控制·授予", "sql_file": "15_lab_center.sql",
     "snippet": "GRANT SELECT ON research_data_guard.lab_acl_demo TO 'rdg_lab_demo'@'localhost'",
     "expect_errno": 0, "expect_msg": "授予后 rdg_lab_demo 读 lab_acl_demo 返回 2 行", "note": "初始仅 USAGE，故未授权读取为 1142"},
    {"tab": "f", "id": "f_revoke", "title": "自主存取控制·回收", "sql_file": "15_lab_center.sql",
     "snippet": "REVOKE SELECT ON research_data_guard.lab_acl_demo FROM 'rdg_lab_demo'@'localhost'",
     "expect_errno": 0, "expect_msg": "回收后再读返回 1142", "note": "回收前页面 ElMessageBox 二次确认"},
    {"tab": "g", "id": "g_for_update", "title": "并发控制·FOR UPDATE 阻塞", "sql_file": "experiments/03_concurrency/01_scenarios.sql",
     "snippet": "BEGIN;\nSELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE;\n-- A 持锁 1.5 s 后 COMMIT；B 期间 UPDATE 被阻塞\nUPDATE lab_lock_demo SET balance = balance + 10 WHERE id = 1;",
     "expect_errno": 0, "expect_msg": "B 等待 ≥1000 ms 后成功；终值 balance=110", "note": "仅写 lab_lock_demo"},
    {"tab": "g", "id": "g_nowait", "title": "并发控制·NOWAIT 立即失败", "sql_file": "experiments/03_concurrency/01_scenarios.sql",
     "snippet": "SELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE NOWAIT",
     "expect_errno": 3572, "expect_msg": "Statement aborted because lock(s) could not be acquired immediately and NOWAIT is set.", "note": "A 提交后 B 重试成功"},
    {"tab": "g", "id": "g_lost_update", "title": "并发控制·丢失更新 vs 串行化", "sql_file": "experiments/03_concurrency/01_scenarios.sql",
     "snippet": "BEGIN; SELECT balance FROM lab_lock_demo WHERE id = 1; -- 两线程同读 100\nUPDATE lab_lock_demo SET balance = 110 WHERE id = 1; COMMIT;",
     "expect_errno": 0, "expect_msg": "无锁终值 110（丢失更新）；FOR UPDATE 终值 120（串行化）", "note": "库默认隔离级别 REPEATABLE-READ"},
    {"tab": "h", "id": "h_bcrypt", "title": "密码加密·bcrypt 聚合统计", "sql_file": "08_admin.sql",
     "snippet": "SELECT COUNT(*) AS total,\n       SUM(CASE WHEN password LIKE '$2b$%' THEN 1 ELSE 0 END) AS bcrypt_count,\n       MIN(CHAR_LENGTH(password)) AS min_len, MAX(CHAR_LENGTH(password)) AS max_len\n  FROM sys_user;",
     "expect_errno": 0, "expect_msg": "3 / 3 为 bcrypt 哈希（$2b$ 前缀，长度 60，cost=12）", "note": "绝不返回任何哈希串"},
    {"tab": "h", "id": "h_ai_readonly", "title": "AI 只读账号反证", "sql_file": "11_immutability_and_ai_readonly.sql",
     "snippet": "SELECT user_id FROM sys_user LIMIT 1  -- 以 rdg_ai_ro 执行",
     "expect_errno": 1142, "expect_msg": "SELECT command denied to user 'rdg_ai_ro'@'localhost' for table 'sys_user'", "note": "P1-4：AI 无法读用户口令哈希"},
]


# ============================================================
# 1. 通用小工具
# ============================================================
def _duration_ms(t0: float) -> int:
    return max(0, int(round((time.perf_counter() - t0) * 1000)))


def _jsonable(obj: Any) -> Any:
    """pymysql 结果 → JSON 可序列化对象（Decimal→float、日期→字符串）。"""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, datetime):
        return obj.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(obj, (bytes, bytearray)):
        return obj.decode("utf-8", errors="replace")
    if isinstance(obj, timedelta):
        total = int(obj.total_seconds())
        return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    return obj


def _human_size(n: int) -> str:
    n = int(n or 0)
    if n >= 1024 * 1024:
        return f"{n / 1048576:.2f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


def _fmt_time(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, timedelta):
        total = int(v.total_seconds())
        return f"{total // 3600:02d}:{(total % 3600) // 60:02d}"
    s = str(v)
    return s[:5] if len(s) >= 5 and s[2] == ":" else s


def write_audit(db: Any, operator_id: int, entity_type: str, entity_id: int, action: str, detail: dict | str) -> None:
    """写入审计日志（调用方 commit；detail 经 redact，超 500 截断）。"""
    d = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    db.add(AuditLog(
        operator_id=operator_id,
        entity_type=entity_type[:32],
        entity_id=entity_id or 0,
        action=action[:32],
        detail=redact(d)[:500],
    ))


def audit_safe(db: Any, operator_id: int, entity_type: str, entity_id: int, action: str, detail: dict | str) -> None:
    """审计失败不得让主流程 500。"""
    try:
        write_audit(db, operator_id, entity_type, entity_id, action, detail)
        db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("写审计失败 action=%s", action)
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass


class LabOpError(Exception):
    """备份等外部子进程失败（携带 HTTP 语义状态码）。"""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message
        super().__init__(message)


# ============================================================
# 2. 总览 / 基线 / 对象计数 / 能力
# ============================================================
def _fetch_baseline(cur: Any) -> dict:
    cur.execute(
        "SELECT (SELECT COUNT(*) FROM dataset) AS dataset_cnt, "
        "       (SELECT COUNT(*) FROM dataset_version) AS version_cnt, "
        "       (SELECT GROUP_CONCAT(CONCAT(version_id, ':', version_no, ':', status) ORDER BY version_id) FROM dataset_version) AS version_rows, "
        "       (SELECT GROUP_CONCAT(CONCAT(version_no, ':', status) ORDER BY version_id) FROM dataset_version) AS version_no_status, "
        "       (SELECT COUNT(*) FROM quality_rule) AS rule_cnt, "
        "       (SELECT COUNT(*) FROM sample_record) AS sample_cnt, "
        "       (SELECT COUNT(*) FROM quality_issue WHERE status = 'open') AS open_cnt, "
        "       (SELECT COUNT(*) FROM sys_user) AS user_cnt"
    )
    r = cur.fetchone()
    draft_id = _resolve_draft_version_id(cur)

    def _v(x: Any) -> int:
        return int(x or 0)

    v_rows = r["version_rows"] or ""
    v_no_status = r.get("version_no_status") or ""
    version_ok = (
        _v(r["version_cnt"]) == 3
        and v_no_status == "V1.0:released,V1.1:released,V1.2:draft"
        and draft_id is not None
        and v_rows.startswith("1:V1.0:released,2:V1.1:released,")
    )
    expected_versions = f"3 (1:V1.0:released, 2:V1.1:released, {draft_id or 'V1.2'}:V1.2:draft)"
    items = [
        {"key": "dataset", "label": "数据集", "expected": "1", "actual": str(_v(r["dataset_cnt"])), "ok": _v(r["dataset_cnt"]) == 1},
        {"key": "dataset_version", "label": "数据版本(含 id/状态)", "expected": expected_versions, "actual": v_rows, "ok": version_ok},
        {"key": "quality_rule", "label": "质检规则", "expected": "9", "actual": str(_v(r["rule_cnt"])), "ok": _v(r["rule_cnt"]) == 9},
        {"key": "sample_record", "label": "样本记录", "expected": "15", "actual": str(_v(r["sample_cnt"])), "ok": _v(r["sample_cnt"]) == 15},
        {"key": "open_issue", "label": "未解决异常", "expected": "1", "actual": str(_v(r["open_cnt"])), "ok": _v(r["open_cnt"]) == 1},
        {"key": "sys_user", "label": "系统用户", "expected": "3", "actual": str(_v(r["user_cnt"])), "ok": _v(r["user_cnt"]) == 3},
    ]
    return {"all_ok": all(i["ok"] for i in items), "draft_version_id": draft_id, "items": items}


def _fetch_object_counts(cur: Any) -> dict:
    cur.execute(
        "SELECT "
        " (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE') AS base_tables, "
        " (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
        "    AND TABLE_NAME NOT LIKE 'lab!_%' ESCAPE '!' AND TABLE_NAME NOT LIKE 'backup!_%' ESCAPE '!') AS business_tables, "
        " (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
        "    AND TABLE_NAME LIKE 'lab!_%' ESCAPE '!') AS lab_tables, "
        " (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
        "    AND TABLE_NAME LIKE 'backup!_%' ESCAPE '!') AS backup_tables, "
        " (SELECT COUNT(*) FROM information_schema.VIEWS WHERE TABLE_SCHEMA = DATABASE()) AS views, "
        " (SELECT COUNT(*) FROM information_schema.VIEWS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'v_lab_dataset_basic') AS lab_views, "
        " (SELECT COUNT(*) FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE() AND ROUTINE_TYPE = 'FUNCTION') AS functions, "
        " (SELECT COUNT(*) FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE() AND ROUTINE_TYPE = 'PROCEDURE') AS procedures, "
        " (SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE()) AS triggers, "
        " (SELECT COUNT(*) FROM information_schema.EVENTS WHERE EVENT_SCHEMA = DATABASE()) AS events, "
        " (SELECT COUNT(DISTINCT table_name, index_name) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() "
        "    AND TABLE_NAME NOT LIKE 'lab!_%' ESCAPE '!' AND TABLE_NAME NOT LIKE 'backup!_%' ESCAPE '!') AS business_indexes"
    )
    r = cur.fetchone()
    return {k: int(r[k] or 0) for k in (
        "base_tables", "business_tables", "lab_tables", "backup_tables", "views",
        "functions", "procedures", "triggers", "events", "business_indexes", "lab_views",
    )} | {"business_views": int(r["views"] or 0) - int(r["lab_views"] or 0)}


def _ping_conn(factory: Any) -> bool:
    try:
        with factory() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 AS ok")
            cur.fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False


def _tool_status(configured: str, exe: str) -> dict:
    ti = find_tool(configured, exe)
    return {"available": ti.path is not None, "source": ti.source, "path": ti.path}


def get_overview(user: Any) -> dict:
    t0 = time.perf_counter()
    try:
        with app_conn() as conn:
            cur = conn.cursor()
            baseline = _fetch_baseline(cur)
            counts = _fetch_object_counts(cur)
    except pymysql.err.MySQLError as exc:
        raise HTTPException(status_code=503, detail=f"数据库暂不可用：{redact(str(exc))[:120]}") from exc

    # rdg_app 看不到 information_schema.TRIGGERS/EVENTS（返回 0 行）→ 有 admin 连接时以 admin 口径重算
    if (settings.LAB_ADMIN_DATABASE_URL or "").strip():
        try:
            with admin_conn() as aconn:
                admin_counts = _fetch_object_counts(aconn.cursor())
            counts.update(admin_counts)
        except Exception:  # noqa: BLE001 admin 不可连通时保留 app 口径
            logger.warning("overview 对象计数未能通过 admin 连接重算，使用 rdg_app 口径", exc_info=True)

    caps = {
        "lab_admin": _ping_conn(admin_conn) if (settings.LAB_ADMIN_DATABASE_URL or "").strip() else False,
        "backup_conn": _ping_conn(lab_db.backup_conn) if (settings.BACKUP_DATABASE_URL or "").strip() else False,
        "lab_demo": _ping_conn(demo_conn) if (settings.LAB_DEMO_DATABASE_URL or "").strip() else False,
        "readonly_conn": bool((settings.READONLY_DATABASE_URL or "").strip()),
        "mysqldump": _tool_status(settings.BACKUP_MYSQLDUMP_PATH, "mysqldump"),
        "mysql": _tool_status(settings.BACKUP_MYSQL_PATH, "mysql"),
        "scheduler": scheduler_status(),
    }
    return {
        "object_counts": counts,
        "baseline": baseline,
        "draft_version_id": baseline.get("draft_version_id"),
        "capabilities": caps,
        "is_admin": user.role == "admin",
        "my_role": user.role,
        "backend_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration_ms": _duration_ms(t0),
    }


def get_catalog(tab: str | None = None) -> dict:
    t0 = time.perf_counter()
    draft_vid: int | None = None
    if not tab or tab == "d":
        try:
            with app_conn() as conn:
                draft_vid = _resolve_draft_version_id(conn.cursor())
        except Exception:  # noqa: BLE001
            draft_vid = None
    items = []
    for raw in LAB_CATALOG:
        if tab and raw["tab"] != tab:
            continue
        item = dict(raw)
        if item["id"] == "d_fn_quality_score" and draft_vid is not None:
            item["snippet"] = f"SELECT fn_quality_score({draft_vid}) AS result"
        items.append(item)
    return {"total": len(items), "items": items, "duration_ms": _duration_ms(t0)}


# ============================================================
# 3. Tab a 视图实验
# ============================================================
def list_views() -> dict:
    t0 = time.perf_counter()
    metas: list[tuple[str, dict]] = [(n, VIEW_META[n]) for n in sorted(VIEW_META)] + [(LAB_VIEW_NAME, LAB_VIEW_META)]
    items = []
    with app_conn() as conn:
        cur = conn.cursor()
        for name, meta in metas:
            if not IDENT_RE.fullmatch(name):
                continue
            try:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM `{name}`")
                cnt: int | None = int(cur.fetchone()["cnt"])
            except pymysql.err.MySQLError:
                cnt = None
            items.append({
                "name": name,
                "row_count": cnt,
                "is_lab_view": name == LAB_VIEW_NAME,
                "updatable": bool(meta.get("updatable")),
                "source_script": meta["source_script"],
                "summary": meta["summary"],
            })
    return {"total": len(items), "items": items, "duration_ms": _duration_ms(t0)}


def _require_view(name: str) -> str:
    if name not in ALLOWED_VIEWS or not IDENT_RE.fullmatch(name):
        raise HTTPException(status_code=404, detail="视图不存在或不在实验清单内")
    return name


def view_rows(name: str, limit: int = 50) -> dict:
    t0 = time.perf_counter()
    _require_view(name)
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT * FROM `{name}` LIMIT %s", (limit,))
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchall()
    return {"view": name, "columns": columns, "rows": _jsonable(rows), "row_count": len(rows), "duration_ms": _duration_ms(t0)}


def view_definition(name: str) -> dict:
    t0 = time.perf_counter()
    _require_view(name)
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute(f"SHOW CREATE VIEW `{name}`")
            row = cur.fetchone()
    except LabConfigMissing as exc:
        raise HTTPException(status_code=503, detail=f"未配置 {exc.attr}，无法查看视图定义") from exc
    ddl = list(row.values())[1] if row else ""
    return {"view": name, "ddl": ddl, "duration_ms": _duration_ms(t0)}


def ensure_view() -> dict:
    t0 = time.perf_counter()
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute(ENSURE_VIEW_DDL)
            conn.commit()
    except LabConfigMissing as exc:
        raise HTTPException(status_code=503, detail=f"未配置 {exc.attr}，无法创建视图") from exc
    return {"view": LAB_VIEW_NAME, "created": True, "ddl": ENSURE_VIEW_DDL, "duration_ms": _duration_ms(t0)}


def demo_query_view() -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(QUERY_VIEW_SQL)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchall()
    return {
        "sql": QUERY_VIEW_SQL, "columns": columns, "rows": _jsonable(rows),
        "row_count": len(rows), "duration_ms": _duration_ms(t0),
    }


def demo_update_view(row_id: int, description: str, db: Any, operator_id: int, *, preview: bool = False) -> dict:
    t0 = time.perf_counter()
    desc = (description or "").strip()
    if not (1 <= len(desc) <= 200):
        raise HTTPException(status_code=400, detail="description 不能为空且长度需在 1~200 字符之间")
    with app_conn() as conn:
        cur = conn.cursor()
        restored = None
        if preview:
            cur.execute("SELECT ENGINE AS engine FROM information_schema.TABLES "
                        "WHERE table_schema = DATABASE() AND table_name = 'lab_view_dataset'")
            if (cur.fetchone() or {}).get("engine") != "InnoDB":
                raise HTTPException(status_code=409, detail="预演需要可回滚的 InnoDB 实验表")
        cur.execute("SELECT id, description FROM lab_view_dataset WHERE id = %s FOR UPDATE", (row_id,))
        old = cur.fetchone()
        if not old:
            raise HTTPException(status_code=404, detail=f"演示行不存在（id={row_id}）")
        cur.execute("UPDATE v_lab_dataset_basic SET description = %s WHERE id = %s", (desc, row_id))
        affected = int(cur.rowcount)
        if not preview:
            conn.commit()
        cur.execute("SELECT id, dataset_code, name, description FROM v_lab_dataset_basic WHERE id = %s", (row_id,))
        view_row = cur.fetchone()
        cur.execute("SELECT id, dataset_code, name, description FROM lab_view_dataset WHERE id = %s", (row_id,))
        base_row = cur.fetchone()
        if preview:
            conn.rollback()
            cur.execute("SELECT description FROM lab_view_dataset WHERE id = %s", (row_id,))
            restored = cur.fetchone()
    synced = bool(view_row and base_row and view_row["description"] == base_row["description"])
    changed = affected > 0
    if not preview:
        audit_safe(db, operator_id, "lab", row_id, "lab_view_update", {
            "id": row_id, "op": "update_view", "affected_rows": affected, "synced": synced, "desc_len": len(desc),
        })
    return {
        "sql": "UPDATE v_lab_dataset_basic SET description = %s WHERE id = %s",
        "affected_rows": affected,
        "changed": changed,
        "rolled_back": preview,
        "restored": bool(restored and restored["description"] == old["description"]) if preview else None,
        "id": row_id,
        "description": desc,
        "old_description": old["description"],
        "view_row": _jsonable(view_row),
        "base_row": _jsonable(base_row),
        "synced": synced,
        "duration_ms": _duration_ms(t0),
    }


def demo_reset_view(row_id: int | None, db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    ids = [int(row_id)] if row_id is not None else sorted(VIEW_SEED)
    for i in ids:
        if i not in VIEW_SEED:
            raise HTTPException(status_code=404, detail=f"演示行不存在（id={i}）")
    with app_conn() as conn:
        cur = conn.cursor()
        for i in ids:
            _code, name, desc = VIEW_SEED[i]
            cur.execute("UPDATE lab_view_dataset SET name = %s, description = %s WHERE id = %s", (name, desc, i))
        conn.commit()
        placeholders = ", ".join(["%s"] * len(ids))
        cur.execute(f"SELECT id, dataset_code, name, description FROM lab_view_dataset WHERE id IN ({placeholders}) ORDER BY id", tuple(ids))
        rows = cur.fetchall()
        cur.execute(f"SELECT id, dataset_code, name, description FROM v_lab_dataset_basic WHERE id IN ({placeholders}) ORDER BY id", tuple(ids))
        view_rows_ = cur.fetchall()
    base_map = {r["id"]: r["description"] for r in rows}
    view_map = {r["id"]: r["description"] for r in view_rows_}
    synced = bool(base_map) and set(base_map) == set(view_map) and all(base_map[k] == view_map[k] for k in base_map)
    audit_safe(db, operator_id, "lab", 0, "lab_view_reset", {"ids": ids})
    return {
        "reset_ids": ids,
        "rows": _jsonable(rows),
        "view_rows": _jsonable(view_rows_),
        "synced": synced,
        "duration_ms": _duration_ms(t0),
    }


# ============================================================
# 4. Tab b 索引实验
# ============================================================
def _hash_demo_summary(cur: Any) -> dict:
    cur.execute(
        "SELECT engine AS engine, table_rows AS tbl_rows FROM information_schema.TABLES "
        " WHERE table_schema = DATABASE() AND table_name = 'lab_hash_demo'"
    )
    t = cur.fetchone()
    if not t:
        return {"table": "lab_hash_demo", "exists": False, "engine": None, "rows": 0,
                "index_name": "idx_lab_hash_key", "index_type": None, "hash_index_count": 0}
    cur.execute("SELECT COUNT(*) AS c FROM lab_hash_demo")
    rows = int(cur.fetchone()["c"])
    cur.execute(
        "SELECT index_name AS idx, index_type AS it FROM information_schema.STATISTICS "
        " WHERE table_schema = DATABASE() AND table_name = 'lab_hash_demo' AND index_type = 'HASH'"
    )
    hs = cur.fetchall()
    return {
        "table": "lab_hash_demo", "exists": True, "engine": t["engine"], "rows": rows,
        "index_name": hs[0]["idx"] if hs else None,
        "index_type": hs[0]["it"] if hs else None,
        "hash_index_count": len(hs),
    }


def list_indexes() -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT table_name AS tb, index_name AS idx, non_unique AS nu, index_type AS it, "
            "       GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols, "
            "       COUNT(*) AS col_cnt "
            "  FROM information_schema.STATISTICS "
            " WHERE table_schema = DATABASE() "
            "   AND table_name NOT LIKE 'lab!_%' ESCAPE '!' "
            "   AND table_name NOT LIKE 'backup!_%' ESCAPE '!' "
            " GROUP BY table_name, index_name, non_unique, index_type "
            " ORDER BY table_name, index_name"
        )
        rows = cur.fetchall()
        items = []
        for r in rows:
            src = _index_source(r["idx"])
            cols = (r["cols"] or "").split(",") if r["cols"] else []
            items.append({
                "table_name": r["tb"],
                "index_name": r["idx"],
                "index_type": r["it"],
                "non_unique": int(r["nu"]),
                "unique": int(r["nu"]) == 0,
                "columns": cols,
                "column_count": int(r["col_cnt"]),
                "source": src,
                "source_label": SOURCE_LABELS[src],
            })
        hash_demo = _hash_demo_summary(cur)

    stats = {
        "total": len(items),
        "unique": sum(1 for i in items if i["unique"]),
        "composite": sum(1 for i in items if i["column_count"] > 1),
        "explicit_idx": sum(1 for i in items if i["source"] == "explicit_idx"),
        "inline_pk": sum(1 for i in items if i["source"] == "inline_pk"),
        "inline_uk": sum(1 for i in items if i["source"] == "inline_uk"),
        "inline_fk": sum(1 for i in items if i["source"] == "inline_fk"),
        "column_rows": sum(i["column_count"] for i in items),
    }
    type_dist: dict[str, int] = {}
    for i in items:
        type_dist[i["index_type"]] = type_dist.get(i["index_type"], 0) + 1
    return {
        "scope": "20 张业务表（不含 lab_* / backup_*）",
        "stats": stats,
        "source_breakdown": {k: stats[k] for k in ("explicit_idx", "inline_pk", "inline_uk", "inline_fk")},
        "type_distribution": type_dist,
        "type_distribution_note": "业务表全部 BTREE；HASH 仅存在于 lab_hash_demo（见 hash_demo / GET /lab/indexes/hash）",
        "items": items,
        "hash_demo": hash_demo,
        "duration_ms": _duration_ms(t0),
    }


def _explain(cur: Any, sql: str) -> dict:
    cur.execute(f"EXPLAIN {sql}")
    return _jsonable(cur.fetchall())


INDEX_ROUNDS = 20


def _compare_index_plans(cur: Any, sqls: list[str]) -> tuple[list[dict], dict | None]:
    """两组 SQL 各预热一次，交替先后顺序，核对每次返回的是同一条城市记录。"""
    plans = []
    for sql in sqls:
        plans.append({"sql": sql, "plan": _explain(cur, sql)[0], "samples": []})
    reference = None
    for n in range(INDEX_ROUNDS + 1):
        for item in (plans if n % 2 == 0 else reversed(plans)):
            start = time.perf_counter_ns()
            cur.execute(item["sql"])
            rows = cur.fetchall()
            elapsed = time.perf_counter_ns() - start
            if reference is None:
                reference = rows
            if rows != reference:
                raise HTTPException(409, "采样期间数据发生变化，请重新测量")
            if n:
                item["samples"].append(elapsed)
            item["matches"] = len(rows)
    for item in plans:
        item["median_ms"] = round(median(item.pop("samples")) / 1_000_000, 4)
    return plans, _jsonable(reference[0]) if reference and len(reference) == 1 else None


def hash_evidence(city_id: int = lab_cities.DEFAULT_CITY) -> dict:
    if city_id not in lab_cities.CITY_NAMES:
        raise HTTPException(400, "请选择列表中的城市")
    with lab_cities.LOCK:
        return _hash_evidence(city_id)


def _hash_evidence(city_id: int) -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT index_name AS idx, index_type AS it, column_name AS col, "
            "       seq_in_index AS seq, cardinality AS card "
            "  FROM information_schema.STATISTICS "
            " WHERE table_schema = DATABASE() AND table_name = 'lab_hash_demo' "
            " ORDER BY index_name, seq_in_index"
        )
        stat_rows = cur.fetchall()
        grouped: dict[str, dict] = {}
        for r in stat_rows:
            g = grouped.setdefault(r["idx"], {"index_name": r["idx"], "index_type": r["it"], "columns": [], "cardinality": None})
            g["columns"].append(r["col"])
            if r["card"] is not None:
                g["cardinality"] = int(r["card"])
        cur.execute(
            "SELECT engine AS engine, table_rows AS tbl_rows FROM information_schema.TABLES "
            " WHERE table_schema = DATABASE() AND table_name = 'lab_hash_demo'"
        )
        tbl = cur.fetchone()
        if not tbl:
            raise HTTPException(status_code=503, detail="表 lab_hash_demo 不存在，请先执行 15_lab_center.sql")
        cur.execute("SELECT COUNT(*) AS c FROM lab_hash_demo")
        row_cnt = int(cur.fetchone()["c"])
        cur.execute("SHOW INDEX FROM lab_hash_demo")
        show_index = [
            {str(k).lower(): _jsonable(v) for k, v in r.items()} for r in cur.fetchall()
        ]
        plain, scan, forced = [
            cur.mogrify(f"SELECT * FROM lab_hash_demo{hint} WHERE bucket_key = %s", (city_id,))
            for hint in ("", " IGNORE INDEX (idx_lab_hash_key)", " FORCE INDEX (idx_lab_hash_key)")
        ]
        explain_plain = _explain(cur, plain)
        benchmark, hit = _compare_index_plans(cur, [scan, forced])
        ready = (row_cnt == lab_cities.ROW_COUNT and hit is not None and hit["bucket_key"] == city_id
                 and "population" in hit)
        # BTREE 对照
        cur.execute(
            "SELECT index_name AS idx, index_type AS it FROM information_schema.STATISTICS "
            " WHERE table_schema = DATABASE() AND table_name = 'quality_issue' AND index_name = 'idx_issue_dashboard' LIMIT 1"
        )
        btree_row = cur.fetchone()
        draft_vid = _resolve_draft_version_id(cur) or 1
        btree_sql = f"SELECT * FROM quality_issue WHERE version_id = {draft_vid} AND status = 'open' AND severity = 'medium'"
        explain_btree = _explain(cur, btree_sql)

    indexes = list(grouped.values())
    hash_count = sum(1 for i in indexes if i["index_type"] == "HASH")
    out = {
        "table": "lab_hash_demo",
        "engine": tbl["engine"],
        "exists": True,
        "rows": row_cnt,
        "indexes": indexes,
        "hash_index_count": hash_count,
        "show_index": show_index,
        "explain": {"sql": f"EXPLAIN {plain}", "rows": explain_plain},
        "benchmark": benchmark,
        "rounds": INDEX_ROUNDS,
        "expected_rows": lab_cities.ROW_COUNT,
        "ready": ready,
        "cities": [{"id": k, "name": v} for k, v in lab_cities.CITY_NAMES.items()],
        "city": {"name": lab_cities.CITY_NAMES[city_id], **hit} if ready else None,
        "explain_forced": {"sql": f"EXPLAIN {forced}", "rows": [benchmark[1]["plan"]]},
        "btree_contrast": {
            "table": "quality_issue",
            "index_name": "idx_issue_dashboard",
            "index_type": btree_row["it"] if btree_row else None,
            "explain": {"sql": f"EXPLAIN {btree_sql}", "rows": explain_btree},
        },
        "note": "EXPLAIN 无 index_type 列（MySQL 8）；HASH 证据取自 information_schema.STATISTICS.index_type 与 SHOW INDEX.Index_type",
        "duration_ms": _duration_ms(t0),
    }
    if not ready:
        out["hint"] = "城市数据未就绪，请管理员点击「重建 HASH 演示数据」重新加载本地快照。"
    return out


def reseed_hash(db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    try:
        before, after = lab_cities.seed()
    except pymysql.err.MySQLError as exc:
        raise HTTPException(503, detail="城市数据导入失败，请检查实验表与 MEMORY 容量") from exc
    audit_safe(db, operator_id, "lab", 0, "lab_index_reseed", {"rows_before": before, "rows_after": after})
    return {"rows_before": before, "rows_after": after, "duration_ms": _duration_ms(t0)}


# ============================================================
# 5. Tab c 完整性实验
# ============================================================
def _case_counts(cur: Any, tables: tuple[str, ...]) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in tables:
        cur.execute(f"SELECT COUNT(*) AS c FROM `{t}`")
        out[t] = int(cur.fetchone()["c"])
    return out


def _ref_snapshot(cur) -> dict:
    cur.execute("SELECT pid, name FROM lab_ref_parent ORDER BY pid")
    parent = list(cur.fetchall())
    cur.execute("SELECT cid, pid FROM lab_ref_child ORDER BY cid")
    return {"parent": parent, "child": list(cur.fetchall())}


def integrity_tables() -> dict:
    with app_conn() as conn:
        return _ref_snapshot(conn.cursor())


def integrity_trial(req, db: Any, operator_id: int) -> dict:
    if maintenance.is_set():
        raise HTTPException(409, "正在恢复数据库，请稍后重试")
    start = time.perf_counter()
    parent = req.table == "parent"
    if parent:
        sql = "INSERT INTO lab_ref_parent (pid, name) VALUES (%s, %s)"
        values = (req.pid, req.name)
    else:
        sql = "INSERT INTO lab_ref_child (cid, pid) VALUES (%s, %s)"
        values = (req.cid, req.pid)
    errno, message, conflict = 0, "", None
    with app_conn(autocommit=False) as conn:
        cur = conn.cursor()
        conn.begin()
        try:
            before = _ref_snapshot(cur)
            if parent:
                # 由数据库按实际排序规则判断名称重复。
                cur.execute("SELECT pid FROM lab_ref_parent WHERE name=%s", (req.name,))
                hit = cur.fetchone()
                if any(row["pid"] == req.pid for row in before["parent"]):
                    conflict = {"key": "pid", "id": req.pid}
                elif hit:
                    conflict = {"key": "name", "id": hit["pid"]}
            elif any(row["cid"] == req.cid for row in before["child"]):
                conflict = {"key": "cid", "id": req.cid}
            elif not any(row["pid"] == req.pid for row in before["parent"]):
                conflict = {"key": "fk", "id": req.pid}
            statement = cur.mogrify(sql, values)
            try:
                cur.execute(sql, values)
            except pymysql.err.IntegrityError as exc:
                errno = int(exc.args[0])
                if errno not in (1062, 1216, 1452):
                    raise
                message = str(exc.args[1])
            during = _ref_snapshot(cur)
        finally:
            conn.rollback()
        after = _ref_snapshot(cur)
    expected = 0 if not conflict else (1452 if conflict["key"] == "fk" else 1062)
    normalized = errno == 1216
    code = 1452 if normalized else errno
    ok = code == expected and len(during[req.table]) == len(before[req.table]) + int(not errno)
    duration = _duration_ms(start)
    audit_safe(db, operator_id, "lab", 0, "lab_integrity_demo", {
        "case_id": "trial_" + req.table, "errno": errno, "ms": duration,
    })
    return {
        "table": req.table, "sql": statement, "conflict": conflict,
        "before": before, "during": during, "after": after,
        "unchanged": before == after, "rolled_back": True, "ok": ok,
        "errno": code, "expect_errno": expected, "normalized_from_1216": normalized,
        "message": message, "duration_ms": duration, "conn_scope": "rdg_app",
        "sqlstate": sqlstate_of(errno) if errno else None,
    }


def _run_integrity_once(conn_factory: Any, case_id: str, is_admin_conn: bool) -> dict:
    meta = CASE_META[case_id]
    errno = 0
    msg = ""
    normalized = False
    with conn_factory() as conn:
        cur = conn.cursor()
        cur.execute("START TRANSACTION")
        rows_before = _case_counts(cur, meta["tables"])
        try:
            cur.execute(meta["sql"])
            conn.rollback()
        except pymysql.err.MySQLError as exc:
            errno = int(exc.args[0])
            msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
            conn.rollback()
            if not is_admin_conn and errno == 1216 and meta["expect_errno"] == 1452:
                # rdg_app 无 RELOAD/REFERENCES 级别细节：MySQL 返回 1216 通用文本，归一到标准码 1452
                errno = 1452
                normalized = True
        rows_after = _case_counts(cur, meta["tables"])
        conn.rollback()
    ok = errno == meta["expect_errno"]
    if errno == 0:
        msg = "未触发预期约束（异常）"
    return {
        "case_id": case_id,
        "title": meta["title"],
        "group": meta["group"],
        "sql": meta["sql"],
        "ok": ok,
        "expect_errno": meta["expect_errno"],
        "errno": errno,
        "sqlstate": sqlstate_of(errno) if errno else None,
        "sqlstate_source": "errno_map",
        "message": msg,
        "rows_before": rows_before,
        "rows_after": rows_after,
        "rolled_back": True,
        "unchanged": rows_before == rows_after,
        "normalized_from_1216": normalized,
    }


def run_integrity(case_id: str, db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    if maintenance.is_set():
        raise HTTPException(status_code=409, detail="实验中心正在执行恢复，请稍后重试")
    use_admin = bool((settings.LAB_ADMIN_DATABASE_URL or "").strip())
    try:
        if use_admin:
            try:
                res = _run_integrity_once(admin_conn, case_id, True)
                res["conn_scope"] = "rdg_lab_admin"
            except pymysql.err.OperationalError:
                # 连接层失败（如配置错误）→ 回退 rdg_app
                logger.warning("admin 连接不可用，完整性演示回退 rdg_app", exc_info=True)
                res = _run_integrity_once(app_conn, case_id, False)
                res["conn_scope"] = "rdg_app"
        else:
            res = _run_integrity_once(app_conn, case_id, False)
            res["conn_scope"] = "rdg_app"
    except pymysql.err.MySQLError as exc:
        raise HTTPException(status_code=503, detail=f"数据库不可用：{redact(str(exc))[:120]}") from exc
    res["duration_ms"] = _duration_ms(t0)
    audit_safe(db, operator_id, "lab", 0, "lab_integrity_demo", {
        "case_id": case_id, "errno": res["errno"], "ms": res["duration_ms"],
    })
    return res


# ============================================================
# 6. Tab d 过程与触发器实验
# ============================================================
def _show_create_definition(cur: Any, kind: str, name: str) -> str:
    if not IDENT_RE.fullmatch(name):
        return ""
    ddl_kw = "FUNCTION" if kind == "function" else "PROCEDURE"
    cur.execute(f"SHOW CREATE {ddl_kw} `{name}`")
    row = cur.fetchone()
    if not row:
        return ""
    for k, v in row.items():
        if str(k).lower().startswith("create "):
            return v or ""
    return ""


def _fill_missing_definitions(cur, functions, procedures):
    missing = [(kind, item) for kind, items in (("function", functions), ("procedure", procedures))
               for item in items if not item["definition"]]
    if not missing:
        return
    identity = "SELECT @@server_uuid AS server_id, DATABASE() AS db_name"
    try:
        cur.execute(identity)
        target = cur.fetchone()
        # 只为当前库中应用账号已可见的例程读取 DDL，不通过备份连接执行例程。
        with backup_conn(autocommit=True) as reader:
            source = reader.cursor()
            source.execute(identity)
            if source.fetchone() != target:
                logger.warning("定义读取连接与应用数据库不一致")
                return
            for kind, item in missing:
                try:
                    item["definition"] = _show_create_definition(source, kind, item["name"])
                except pymysql.err.MySQLError:
                    logger.warning("无法读取例程定义 %s", item["name"])
    except (LabConfigMissing, pymysql.err.MySQLError):
        logger.warning("例程定义读取连接不可用")


def list_routines() -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT ROUTINE_NAME AS n, ROUTINE_TYPE AS t, DTD_IDENTIFIER AS ret, "
            "       CREATED AS created, LAST_ALTERED AS altered "
            "  FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE() "
            " ORDER BY ROUTINE_TYPE, ROUTINE_NAME"
        )
        rows = cur.fetchall()
        cur.execute(
            "SELECT SPECIFIC_NAME AS n, ORDINAL_POSITION AS pos, PARAMETER_MODE AS mode, "
            "       PARAMETER_NAME AS pname, DTD_IDENTIFIER AS dtype "
            "  FROM information_schema.PARAMETERS "
            " WHERE SPECIFIC_SCHEMA = DATABASE() AND ORDINAL_POSITION > 0 "
            " ORDER BY SPECIFIC_NAME, ORDINAL_POSITION"
        )
        param_map: dict[str, list[dict]] = defaultdict(list)
        for p in cur.fetchall():
            param_map[p["n"]].append({"name": p["pname"], "type": p["dtype"], "mode": p["mode"]})
        draft_vid = _resolve_draft_version_id(cur)
        default_args_map: dict[str, list[int]] = {
            "fn_quality_score": [draft_vid] if draft_vid is not None else [1],
            "fn_issue_rate": [draft_vid] if draft_vid is not None else [1],
            "fn_version_root": [draft_vid] if draft_vid is not None else [1],
            "sp_version_diff": [1, 2],
            "sp_compare_experiment": [1, 2],
        }
        functions: list[dict] = []
        procedures: list[dict] = []
        for r in rows:
            name = r["n"]
            kind = "function" if r["t"] == "FUNCTION" else "procedure"
            try:
                definition = _show_create_definition(cur, kind, name)
            except pymysql.err.MySQLError:
                definition = ""
            wl = ROUTINE_WHITELIST.get(name)
            item = {
                "name": name,
                "return_type": r["ret"] if kind == "function" else None,
                "params": param_map.get(name, []),
                "created": _jsonable(r["created"]),
                "last_altered": _jsonable(r["altered"]),
                "callable": name in ROUTINE_WHITELIST,
                "definition": definition,
                "expect": _format_routine_expect(name, draft_vid) if wl else None,
                "default_args": default_args_map.get(name) if wl else None,
                "reason": None if name in ROUTINE_WHITELIST else "写/维护过程：仅展示定义，不开放调用",
            }
            (functions if kind == "function" else procedures).append(item)
        _fill_missing_definitions(cur, functions, procedures)
    return {
        "counts": {"functions": len(functions), "procedures": len(procedures)},
        "draft_version_id": draft_vid,
        "functions": functions,
        "procedures": procedures,
        "duration_ms": _duration_ms(t0),
    }


def run_routine(name: str, args: list[int], db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    wl = ROUTINE_WHITELIST.get(name)
    if not wl:
        raise HTTPException(
            status_code=400,
            detail="该过程/函数不在安全调用白名单内（仅允许 3 个只读函数与 sp_version_diff/sp_compare_experiment）",
        )
    params = wl["params"]
    if len(args) != len(params):
        raise HTTPException(status_code=400, detail=f"参数个数不匹配：{name} 需要 {len(params)} 个参数")
    for v in args:
        if not isinstance(v, int) or v < 0 or v > 2**63 - 1:
            raise HTTPException(status_code=400, detail="参数必须为 0~9223372036854775807 的整数")
    if maintenance.is_set():
        raise HTTPException(status_code=409, detail="实验中心正在执行恢复，请稍后重试")

    display_sql = (
        f"SELECT {name}({', '.join(str(a) for a in args)}) AS result"
        if wl["kind"] == "function"
        else f"CALL {name}({', '.join(str(a) for a in args)})"
    )
    with app_conn() as conn:
        cur = conn.cursor()
        try:
            if wl["kind"] == "function":
                sql = f"SELECT {name}({', '.join(['%s'] * len(params))}) AS result"
                cur.execute(sql, tuple(args))
            else:
                sql = f"CALL {name}({', '.join(['%s'] * len(params))})"
                cur.execute(sql, tuple(args))
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchall()
            extra = 0
            while cur.nextset():
                if cur.description:
                    extra += 1
        except pymysql.err.MySQLError as exc:
            conn.rollback()
            errno = int(exc.args[0]) if exc.args else 0
            message = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
            raise HTTPException(status_code=400, detail=f"过程/函数执行失败（errno={errno}）：{redact(message)[:160]}") from exc
        finally:
            try:
                conn.rollback()
            except Exception:  # noqa: BLE001
                pass
    rows_j = _jsonable(rows)
    audit_safe(db, operator_id, "lab", 0, "lab_routine_call", {"name": name, "args": args, "rows": len(rows_j)})
    return {
        "name": name,
        "kind": wl["kind"],
        "sql": display_sql,
        "args": args,
        "columns": columns,
        "rows": rows_j,
        "row_count": len(rows_j),
        "extra_result_sets": extra,
        "expect_note": _format_routine_expect(name, args[0] if len(args) == 1 else None),
        "duration_ms": _duration_ms(t0),
    }


def _trigger_missing_admin() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="未配置 LAB_ADMIN_DATABASE_URL，无法读取触发器清单（rdg_app 无 TRIGGER 权限）",
    )


def list_triggers() -> dict:
    t0 = time.perf_counter()
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT TRIGGER_NAME AS name, EVENT_OBJECT_TABLE AS tbl, ACTION_TIMING AS timing, "
                "       EVENT_MANIPULATION AS evt, ACTION_ORDER AS ord, CREATED AS created, "
                "       ACTION_STATEMENT AS body "
                "  FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE() "
                " ORDER BY EVENT_OBJECT_TABLE, ACTION_TIMING, EVENT_MANIPULATION, ACTION_ORDER"
            )
            rows = cur.fetchall()
    except LabConfigMissing as exc:
        raise _trigger_missing_admin() from exc
    items = []
    by_table: dict[str, int] = {}
    for r in rows:
        name = r["name"]
        meta = TRIGGER_META.get(name, {"source_script": "未知", "summary": ""})
        by_table[r["tbl"]] = by_table.get(r["tbl"], 0) + 1
        items.append({
            "name": name,
            "table": r["tbl"],
            "timing": r["timing"],
            "event": r["evt"],
            "ord": int(r["ord"] or 0),
            "created": _jsonable(r["created"]),
            "source_script": meta["source_script"],
            "summary": meta["summary"],
            "body_preview": (str(r["body"] or "")[:160]),
        })
    return {
        "total": len(items),
        "by_table": [{"table": t, "count": c} for t, c in sorted(by_table.items())],
        "items": items,
        "duration_ms": _duration_ms(t0),
    }


def trigger_detail(name: str) -> dict:
    t0 = time.perf_counter()
    if name not in TRIGGER_META or not IDENT_RE.fullmatch(name):
        raise HTTPException(status_code=404, detail="触发器不存在或不在清单内")
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute(f"SHOW CREATE TRIGGER `{name}`")
            row = cur.fetchone()
    except LabConfigMissing as exc:
        raise _trigger_missing_admin() from exc
    ddl = ""
    if row:
        for k, v in row.items():
            if "original statement" in str(k).lower():
                ddl = v or ""
                break
    meta = TRIGGER_META[name]
    return {
        "name": name, "table": meta["table"], "source_script": meta["source_script"],
        "summary": meta["summary"], "ddl": ddl, "duration_ms": _duration_ms(t0),
    }


def run_trigger_demo(version_id: int, db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    if version_id not in (1, 2):
        raise HTTPException(status_code=400, detail="仅支持演示已发布版本（version_id=1 或 2）")
    if maintenance.is_set():
        raise HTTPException(status_code=409, detail="实验中心正在执行恢复，请稍后重试")
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT version_no, status FROM dataset_version WHERE version_id = %s", (version_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"版本不存在（version_id={version_id}）")
        if row["status"] != "released":
            raise HTTPException(status_code=409, detail="目标版本不是已发布状态，无法演示防篡改触发器")
        before = row["version_no"]

        errno = 0
        msg = ""
        cur.execute("START TRANSACTION")
        try:
            cur.execute("UPDATE dataset_version SET version_no = %s WHERE version_id = %s", ("V9.9", version_id))
        except pymysql.err.MySQLError as exc:
            errno = int(exc.args[0])
            msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
        finally:
            conn.rollback()
        cur.execute("SELECT version_no FROM dataset_version WHERE version_id = %s", (version_id,))
        after = cur.fetchone()["version_no"]

        # 对照：同语句对 draft 版本（动态解析 V1.2）在回滚事务内允许通过
        control: dict | None = None
        draft_vid = _resolve_draft_version_id(cur)
        draft = None
        if draft_vid is not None:
            cur.execute("SELECT status, version_no FROM dataset_version WHERE version_id = %s", (draft_vid,))
            draft = cur.fetchone()
        if draft_vid is not None and draft and draft["status"] == "draft":
            cur.execute("START TRANSACTION")
            c_errno = 0
            c_affected = 0
            try:
                cur.execute("UPDATE dataset_version SET version_no = %s WHERE version_id = %s", ("V9.9", draft_vid))
                c_affected = int(cur.rowcount)
            except pymysql.err.MySQLError as exc:
                c_errno = int(exc.args[0])
            finally:
                conn.rollback()
            control = {"version_id": draft_vid, "status": draft["status"], "allowed": c_errno == 0 and c_affected == 1,
                       "affected_rows": c_affected, "errno": c_errno, "version_no_after_rollback": draft["version_no"]}
    ok = errno == 1644 and after == before
    if errno == 0:
        msg = "未触发防篡改触发器（异常）"
    audit_safe(db, operator_id, "version", version_id, "lab_trigger_demo", {
        "version_id": version_id, "errno": errno, "unchanged": after == before,
    })
    return {
        "sql": f"UPDATE dataset_version SET version_no = 'V9.9' WHERE version_id = {version_id}",
        "ok": ok,
        "expect_errno": 1644,
        "errno": errno,
        "sqlstate": sqlstate_of(errno) if errno else None,
        "sqlstate_source": "errno_map",
        "message": msg,
        "version_before": before,
        "version_after": after,
        "unchanged": after == before,
        "trigger_hint": "trg_version_before_update（13_sprint_enhance.sql 重定义）",
        "control": control,
        "duration_ms": _duration_ms(t0),
    }


# ============================================================
# 7. Tab e 备份 / 恢复 / 调度
# ============================================================
def _backup_target(pre_restore: bool) -> Path:
    d = backup_dir_path()
    d.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"research_data_guard_pre_restore_{stamp}" if pre_restore else f"research_data_guard_{stamp}"
    target = d / f"{base}.sql"
    n = 2
    while target.exists():
        target = d / f"{base}_{n}.sql"
        n += 1
    return target


def _insert_backup_record(file_name: str, file_size: int, trigger_type: str,
                          operator_id: int | None, status: str, error_msg: str | None,
                          duration_ms: int) -> tuple[int, str | None]:
    """写 backup_record（rdg_app 有 DML 权限）；返回 (backup_id, created_at)。"""
    try:
        with app_conn(autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO backup_record (file_name, file_size, trigger_type, operator_id, status, error_msg, duration_ms) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (file_name, int(file_size), trigger_type, operator_id, status,
                 (redact(error_msg)[:400] if error_msg else None), int(duration_ms)),
            )
            bid = int(cur.lastrowid)
            cur.execute("SELECT created_at FROM backup_record WHERE backup_id = %s", (bid,))
            created = cur.fetchone()
            return bid, _jsonable(created["created_at"]) if created else None
    except Exception:  # noqa: BLE001
        logger.exception("写入 backup_record 失败 file=%s", file_name)
        return 0, None


def _run_dump(trigger_type: str, operator_id: int | None, pre_restore: bool = False) -> dict:
    """执行一次 mysqldump（调用方保证已持有 BACKUP_LOCK），写台账，返回结果字典或抛 LabOpError。"""
    t0 = time.perf_counter()
    if not (settings.BACKUP_DATABASE_URL or "").strip():
        raise LabOpError(503, "未配置 BACKUP_DATABASE_URL，无法执行备份")
    p = lab_db.conn_params("BACKUP_DATABASE_URL")
    tool = find_tool(settings.BACKUP_MYSQLDUMP_PATH, "mysqldump")
    if not tool.path:
        raise LabOpError(503, "未找到 mysqldump.exe，请在 backend/.env 配置 BACKUP_MYSQLDUMP_PATH")
    target = _backup_target(pre_restore)
    args = [
        tool.path, "-h", p["host"], "-P", str(p["port"]), "-u", p["user"],
        "--default-character-set=utf8mb4", "--single-transaction", "--routines",
        "--triggers", "--events", "--no-tablespaces", "--set-gtid-purged=OFF",
        p["database"],
    ]
    env = os.environ.copy()
    env["MYSQL_PWD"] = p["password"]
    rc = -99
    stderr_txt = ""
    try:
        with open(target, "wb") as fout:
            proc = subprocess.run(args, stdout=fout, stderr=subprocess.PIPE, env=env, timeout=120, shell=False)
        rc = proc.returncode
        stderr_txt = redact(proc.stderr.decode("utf-8", errors="replace"))[:400]
    except subprocess.TimeoutExpired:
        rc = -1
        stderr_txt = "mysqldump 超时（>120s）"
    except OSError as exc:
        rc = -2
        stderr_txt = redact(f"无法启动 mysqldump：{exc}")[:400]
    duration_ms = _duration_ms(t0)
    size = target.stat().st_size if target.exists() else 0
    ok = rc == 0 and size > 0
    if not ok:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        size = 0
    err_msg = None if ok else (stderr_txt or f"mysqldump 退出码 {rc}")
    bid, created_at = _insert_backup_record(
        target.name, size, trigger_type, operator_id, "success" if ok else "failed", err_msg, duration_ms,
    )
    if not ok:
        suffix = f"（已记录 backup_record#{bid}）" if bid else ""
        raise LabOpError(503, f"备份失败：{err_msg[:120]}{suffix}")
    return {
        "backup_id": bid,
        "file_name": target.name,
        "file_size": size,
        "file_size_human": _human_size(size),
        "trigger_type": trigger_type,
        "status": "success",
        "duration_ms": duration_ms,
        "operator_id": operator_id,
        "created_at": created_at,
    }


def create_backup(db: Any, operator_id: int) -> dict:
    if maintenance.is_set():
        raise HTTPException(status_code=409, detail="实验中心正在执行恢复，请稍后重试")
    if not BACKUP_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="备份任务正在进行中，请稍后再试")
    try:
        try:
            res = _run_dump("manual", operator_id)
        except LabOpError as exc:
            audit_safe(db, operator_id, "backup", 0, "lab_backup_create", {
                "ok": False, "trigger_type": "manual", "error": exc.message[:160],
            })
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        audit_safe(db, operator_id, "backup", res["backup_id"], "lab_backup_create", {
            "backup_id": res["backup_id"], "file_name": res["file_name"], "size": res["file_size"],
            "ms": res["duration_ms"], "ok": True, "trigger_type": "manual",
        })
        return res
    finally:
        BACKUP_LOCK.release()


def list_backups(limit: int = 50) -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT b.backup_id, b.file_name, b.file_size, b.trigger_type, b.status, b.error_msg, "
            "       b.duration_ms, b.operator_id, b.created_at, COALESCE(u.display_name, '系统调度') AS operator_name "
            "  FROM backup_record b LEFT JOIN sys_user u ON u.user_id = b.operator_id "
            " ORDER BY b.created_at DESC, b.backup_id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
        cur.execute("SELECT keep_n FROM backup_schedule WHERE id = 1")
        srow = cur.fetchone()
    base = backup_dir_path()
    items = []
    for r in rows:
        fname = r["file_name"]
        exists = False
        if fname and "." in fname and ".." not in fname and "/" not in fname and "\\" not in fname:
            try:
                exists = (base / fname).is_file()
            except OSError:
                exists = False
        item = _jsonable(r)
        item["file_size_human"] = _human_size(int(r["file_size"] or 0))
        item["file_exists"] = exists
        items.append(item)
    file_count = 0
    total_bytes = 0
    if base.is_dir():
        for f in base.glob("*.sql"):
            try:
                if f.is_file():
                    file_count += 1
                    total_bytes += f.stat().st_size
            except OSError:
                continue
    keep_n = int(srow["keep_n"]) if srow else int(settings.BACKUP_KEEP_N)
    return {
        "total": len(items),
        "items": items,
        "dir": str(settings.BACKUP_DIR or "backups"),
        "file_count_on_disk": file_count,
        "disk_total_mb": round(total_bytes / 1048576, 2),
        "keep_n": keep_n,
        "duration_ms": _duration_ms(t0),
    }


SAFE_FILE_RE = re.compile(r"^[A-Za-z0-9_.-]+\.sql$")


def _safe_backup_path(file_name: str) -> Path:
    if not SAFE_FILE_RE.fullmatch(file_name or "") or ".." in file_name:
        raise HTTPException(status_code=400, detail="备份文件名非法")
    base = backup_dir_path().resolve()
    target = (base / file_name).resolve()
    if target != base and base not in target.parents:
        raise HTTPException(status_code=400, detail="备份文件路径越界")
    return target


def backup_download_path(backup_id: int) -> tuple[Path, str]:
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT file_name FROM backup_record WHERE backup_id = %s", (backup_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="备份记录不存在")
    file_name = row["file_name"]
    target = _safe_backup_path(file_name)
    if not target.is_file():
        raise HTTPException(status_code=410, detail="备份文件已被保留策略清理，无法下载")
    return target, file_name


def _schedule_keep_n() -> int:
    try:
        with app_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT keep_n FROM backup_schedule WHERE id = 1")
            row = cur.fetchone()
        if row:
            return int(row["keep_n"])
    except Exception:  # noqa: BLE001
        logger.exception("读取 keep_n 失败，回落配置默认值")
    return int(settings.BACKUP_KEEP_N)


def _prune_candidates(keep_n: int) -> dict:
    keep_n = max(1, int(keep_n))
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT backup_id, file_name FROM backup_record "
            " WHERE trigger_type IN ('manual', 'schedule') AND status = 'success' "
            " ORDER BY created_at DESC, backup_id DESC"
        )
        cands = cur.fetchall()
    kept = cands[:keep_n]
    rest = cands[keep_n:]
    deleted: list[dict] = []
    missing: list[dict] = []
    failed: list[dict] = []
    freed = 0
    for r in rest:
        try:
            target = _safe_backup_path(r["file_name"])
        except HTTPException:
            failed.append({"backup_id": r["backup_id"], "file_name": r["file_name"], "reason": "文件名非法"})
            continue
        if target.is_file():
            try:
                size = target.stat().st_size
                target.unlink()
                freed += size
                deleted.append({"backup_id": r["backup_id"], "file_name": r["file_name"], "bytes": size})
            except OSError as exc:
                failed.append({"backup_id": r["backup_id"], "file_name": r["file_name"],
                               "reason": redact(str(exc))[:80]})
        else:
            missing.append({"backup_id": r["backup_id"], "file_name": r["file_name"]})
    return {
        "keep_n": keep_n,
        "kept": [{"backup_id": k["backup_id"], "file_name": k["file_name"]} for k in kept],
        "deleted": deleted,
        "missing_files": missing,
        "failed": failed,
        "freed_bytes": freed,
    }


def prune_backups(db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    keep_n = _schedule_keep_n()
    res = _prune_candidates(keep_n)
    res["duration_ms"] = _duration_ms(t0)
    audit_safe(db, operator_id, "backup", 0, "lab_backup_prune", {
        "keep_n": res["keep_n"], "deleted": len(res["deleted"]), "freed": res["freed_bytes"],
    })
    return res


def get_schedule() -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, enabled, interval_hours, daily_time, keep_n, last_run_at, next_run_at, updated_by, updated_at "
            "  FROM backup_schedule WHERE id = 1"
        )
        row = cur.fetchone()
        cur.execute("SELECT NOW() AS now")
        db_now = cur.fetchone()["now"]
    configured = row is not None
    if row:
        data = {
            "configured": True,
            "enabled": bool(int(row["enabled"] or 0)),
            "interval_hours": int(row["interval_hours"]),
            "daily_time": _fmt_time(row["daily_time"]),
            "keep_n": int(row["keep_n"]),
            "last_run_at": _jsonable(row["last_run_at"]),
            "next_run_at": _jsonable(row["next_run_at"]),
            "updated_by": row["updated_by"],
            "updated_at": _jsonable(row["updated_at"]),
        }
    else:
        data = {
            "configured": False,
            "enabled": False,
            "interval_hours": 6,
            "daily_time": None,
            "keep_n": int(settings.BACKUP_KEEP_N),
            "last_run_at": None,
            "next_run_at": None,
            "updated_by": None,
            "updated_at": None,
        }
    data["scheduler"] = scheduler_status()
    data["server_time"] = _jsonable(db_now)
    data["duration_ms"] = _duration_ms(t0)
    return data


def update_schedule(req: Any, db: Any, operator_id: int) -> dict:
    """PUT /lab/backup-schedule：写配置并用数据库 NOW() 计算 next_run_at。"""
    t0 = time.perf_counter()
    daily_time = req.daily_time or None
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO backup_schedule (id, enabled, interval_hours, keep_n) VALUES (1, 0, 6, 7) "
            "ON DUPLICATE KEY UPDATE id = id"
        )
        if not req.enabled:
            cur.execute(
                "UPDATE backup_schedule SET enabled = 0, interval_hours = %s, daily_time = %s, keep_n = %s, "
                "       next_run_at = NULL, updated_by = %s, updated_at = NOW() WHERE id = 1",
                (req.interval_hours, daily_time, req.keep_n, operator_id),
            )
        elif daily_time:
            cur.execute(
                "UPDATE backup_schedule SET enabled = 1, interval_hours = %s, daily_time = %s, keep_n = %s, "
                "       next_run_at = IF(TIMESTAMP(CURDATE(), %s) > NOW(), TIMESTAMP(CURDATE(), %s), "
                "                         TIMESTAMP(CURDATE() + INTERVAL 1 DAY, %s)), "
                "       updated_by = %s, updated_at = NOW() WHERE id = 1",
                (req.interval_hours, daily_time, req.keep_n, daily_time, daily_time, daily_time, operator_id),
            )
        else:
            cur.execute(
                "UPDATE backup_schedule SET enabled = 1, interval_hours = %s, daily_time = NULL, keep_n = %s, "
                "       next_run_at = NOW() + INTERVAL %s HOUR, updated_by = %s, updated_at = NOW() WHERE id = 1",
                (req.interval_hours, req.keep_n, req.interval_hours, operator_id),
            )
        conn.commit()
    data = get_schedule()
    data["duration_ms"] = _duration_ms(t0)
    audit_safe(db, operator_id, "backup", 1, "lab_backup_schedule", {
        "enabled": req.enabled, "interval_hours": req.interval_hours, "keep_n": req.keep_n,
        "daily_time": daily_time, "next_run_at": data.get("next_run_at"),
    })
    return data


# ---- 恢复 ----
DEFINER_RE = re.compile(
    r"DEFINER\s*=\s*(?:`(?:[^`]|``)+`|'[^']*'|[A-Za-z0-9_.]+)\s*@\s*(?:`(?:[^`]|``)*`|'[^']*'|[A-Za-z0-9_.%]+)"
)


def _recompute_next_run_after_restore() -> None:
    """恢复后重算 next_run_at（避免调度器因台账回退立刻再跑一次备份）。"""
    try:
        with app_conn(autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute("SELECT enabled, interval_hours, daily_time FROM backup_schedule WHERE id = 1")
            s = cur.fetchone()
            if not s or int(s["enabled"] or 0) != 1:
                return
            t = _fmt_time(s["daily_time"])
            if t:
                cur.execute(
                    "UPDATE backup_schedule SET next_run_at = IF(TIMESTAMP(CURDATE(), %s) > NOW(), "
                    "       TIMESTAMP(CURDATE(), %s), TIMESTAMP(CURDATE() + INTERVAL 1 DAY, %s)), "
                    "       updated_at = NOW() WHERE id = 1",
                    (t, t, t),
                )
            else:
                cur.execute(
                    "UPDATE backup_schedule SET next_run_at = NOW() + INTERVAL %s HOUR, updated_at = NOW() WHERE id = 1",
                    (int(s["interval_hours"]),),
                )
    except Exception:  # noqa: BLE001
        logger.exception("恢复后重算 next_run_at 失败")


def _do_restore(db: Any, backup_id: int, file_name: str, target: Path, operator_id: int) -> dict:
    from app.core.database import engine  # 延迟导入，避免循环依赖

    t0 = time.perf_counter()
    admin_params = lab_db.conn_params("LAB_ADMIN_DATABASE_URL")  # LabConfigMissing → 503
    mysql_tool = find_tool(settings.BACKUP_MYSQL_PATH, "mysql")
    if not mysql_tool.path:
        raise HTTPException(status_code=503, detail="未找到 mysql.exe，请在 backend/.env 配置 BACKUP_MYSQL_PATH")

    # 步骤 b：恢复前快照（自动，trigger_type='pre_restore'）
    try:
        pre = _run_dump("pre_restore", operator_id, pre_restore=True)
    except LabOpError as exc:
        raise HTTPException(status_code=503, detail=f"恢复前快照失败：{exc.message}") from exc

    # 步骤 c：剥离 DEFINER 写临时文件
    try:
        raw_text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise HTTPException(status_code=410, detail="备份文件已被保留策略清理，无法下载") from exc
    cleaned, stripped = DEFINER_RE.subn("", raw_text)
    tmp_path = backup_dir_path() / f"_restore_tmp_{os.getpid()}.sql"
    import_ms = 0
    try:
        tmp_path.write_text(cleaned, encoding="utf-8", errors="replace")

        # 步骤 d：以 rdg_lab_admin 流式导入
        env = os.environ.copy()
        env["MYSQL_PWD"] = admin_params["password"]
        args = [
            mysql_tool.path, "-h", admin_params["host"], "-P", str(admin_params["port"]),
            "-u", admin_params["user"], "--default-character-set=utf8mb4", admin_params["database"],
        ]
        it0 = time.perf_counter()
        try:
            with open(tmp_path, "rb") as fin:
                proc = subprocess.run(
                    args, stdin=fin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    env=env, timeout=180, shell=False,
                )
            rc = proc.returncode
            err_txt = redact(proc.stderr.decode("utf-8", errors="replace")).strip()[:200]
        except subprocess.TimeoutExpired:
            rc = -1
            err_txt = "mysql 导入超时（>180s）"
        except OSError as exc:
            rc = -2
            err_txt = redact(f"无法启动 mysql：{exc}")[:200]
        import_ms = _duration_ms(it0)
        if rc != 0:
            raise HTTPException(
                status_code=503,
                detail=f"恢复失败：{err_txt or ('mysql 退出码 %s' % rc)}；回滚快照：{pre['file_name']}",
            )
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass

    # 步骤 e：丢弃池化连接
    try:
        engine.dispose()
        readonly_engine.dispose()
    except Exception:  # noqa: BLE001
        logger.exception("dispose 连接池失败")

    # 步骤 e2：修复例程级授权（导入时 DROP PROCEDURE/FUNCTION 会清除 mysql.procs_priv 授权）
    regranted = 0
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            for stmt in RESTORE_ROUTINE_REGRANTS:
                cur.execute(stmt)
            conn.commit()
        regranted = len(RESTORE_ROUTINE_REGRANTS)
    except Exception:  # noqa: BLE001 —— 重授失败不影响恢复结果，但需留痕
        logger.exception("恢复后重授 rdg_ro 例程级 EXECUTE 失败")

    # 步骤 f：校验 20 张业务表存在 + 基线守恒
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT table_name AS tn FROM information_schema.TABLES "
            " WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"
        )
        present = {r["tn"] for r in cur.fetchall()}
        missing = [t for t in BUSINESS_TABLES if t not in present]
        baseline = _fetch_baseline(cur)
        counts = _fetch_object_counts(cur)
    # rdg_app 看不到 information_schema.TRIGGERS/EVENTS（返回 0 行）→ 恢复后同样用 admin 口径重算
    if (settings.LAB_ADMIN_DATABASE_URL or "").strip():
        try:
            with admin_conn() as aconn:
                counts.update(_fetch_object_counts(aconn.cursor()))
        except Exception:  # noqa: BLE001 admin 不可连通时保留 app 口径
            logger.warning("恢复后对象计数未能通过 admin 连接重算，使用 rdg_app 口径", exc_info=True)
    if missing or not baseline["all_ok"]:
        bad_items = [i["key"] for i in baseline["items"] if not i["ok"]]
        raise HTTPException(
            status_code=500,
            detail=f"恢复校验失败：缺失对象 {missing or '无'}；基线不守恒 {bad_items or '无'}；请使用回滚快照 {pre['file_name']}",
        )

    # 步骤 g：补录 pre_restore 记录 + 审计 + 重算 next_run_at
    pre_id = 0
    try:
        with app_conn(autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO backup_record (file_name, file_size, trigger_type, operator_id, status, duration_ms) "
                "SELECT %s, %s, 'pre_restore', %s, 'success', %s FROM DUAL "
                " WHERE NOT EXISTS (SELECT 1 FROM backup_record WHERE file_name = %s)",
                (pre["file_name"], pre["file_size"], operator_id, pre["duration_ms"], pre["file_name"]),
            )
            cur.execute("SELECT backup_id FROM backup_record WHERE file_name = %s ORDER BY backup_id LIMIT 1", (pre["file_name"],))
            prow = cur.fetchone()
            pre_id = int(prow["backup_id"]) if prow else 0
    except Exception:  # noqa: BLE001
        logger.exception("恢复后补录 pre_restore 记录失败")

    _recompute_next_run_after_restore()

    total_ms = _duration_ms(t0)
    # 审计：连接池已 dispose，先结束旧事务让会话重新取连接
    try:
        db.rollback()
    except Exception:  # noqa: BLE001
        pass
    audit_safe(db, operator_id, "backup", backup_id, "lab_backup_restore", {
        "backup_id": backup_id, "file_name": file_name, "pre_restore_file": pre["file_name"],
        "definer_stripped": stripped, "ms": total_ms, "baseline_ok": baseline["all_ok"],
        "regranted": regranted, "ok": True,
    })

    return {
        "restored": True,
        "backup_id": backup_id,
        "file_name": file_name,
        "pre_restore_file": pre["file_name"],
        "pre_restore_id": pre_id,
        "definer_stripped": stripped,
        "import_duration_ms": import_ms,
        "object_counts": counts,
        "baseline": baseline,
        "regranted_routines": regranted,
        "duration_ms": total_ms,
        "note": "整库 in-place 恢复到备份时刻（含 audit_log / backup_record / sys_user.password）；已补录 pre_restore 台账与本次恢复审计",
    }


def restore_backup(db: Any, backup_id: int, confirm: str, operator_id: int) -> dict:
    # 未带确认词：零副作用、最先校验
    if (confirm or "").strip() != "RESTORE":
        raise HTTPException(status_code=400, detail="需输入 RESTORE 确认")
    # 关键：结束请求会话上的只读事务（get_current_user 读过 sys_user），否则其元数据锁会阻塞导入的 DROP/CREATE TABLE
    try:
        db.rollback()
    except Exception:  # noqa: BLE001
        pass
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT backup_id, file_name FROM backup_record WHERE backup_id = %s", (backup_id,))
        rec = cur.fetchone()
    if not rec:
        raise HTTPException(status_code=404, detail="备份记录不存在")
    file_name = rec["file_name"]
    target = _safe_backup_path(file_name)
    if not target.is_file():
        raise HTTPException(status_code=410, detail="备份文件已被清理或不存在，无法恢复")
    size = target.stat().st_size
    if size < 1024:
        raise HTTPException(status_code=400, detail="备份文件校验失败：不是有效的 mysqldump 输出")
    try:
        head_txt = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise HTTPException(status_code=410, detail="备份文件已被清理或不存在，无法恢复") from exc
    if "CREATE TABLE" not in head_txt:
        raise HTTPException(status_code=400, detail="备份文件校验失败：不是有效的 mysqldump 输出")

    if not (settings.LAB_ADMIN_DATABASE_URL or "").strip():
        raise LabConfigMissing("LAB_ADMIN_DATABASE_URL")

    if not RESTORE_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="恢复任务正在进行中，请稍后再试")
    try:
        if maintenance.is_set() or not BACKUP_LOCK.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="备份任务正在进行中，请稍后再试")
        try:
            maintenance.set()
            try:
                return _do_restore(db, backup_id, file_name, target, operator_id)
            finally:
                maintenance.clear()
        finally:
            BACKUP_LOCK.release()
    finally:
        RESTORE_LOCK.release()


# ============================================================
# 8. Tab f 自主存取控制实验
# ============================================================
def _acl_admin_missing(what: str = "查看授权") -> HTTPException:
    return HTTPException(status_code=503, detail=f"未配置 LAB_ADMIN_DATABASE_URL，无法{what}（需 SELECT ON mysql.* 权限）")


def _grants_for(cur: Any, user: str, host: str) -> list[str]:
    if user not in ACCOUNT_WHITELIST or host not in ("localhost", "%"):
        raise HTTPException(status_code=400, detail="账号不在白名单内")
    cur.execute(f"SHOW GRANTS FOR '{user}'@'{host}'")
    return [str(list(r.values())[0]) for r in cur.fetchall()]


def acl_accounts() -> dict:
    t0 = time.perf_counter()
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT user AS u, host AS h, plugin AS p, (authentication_string <> '') AS has_pwd, "
                "       (account_locked = 'Y') AS locked "
                "  FROM mysql.user WHERE user LIKE 'rdg!_%' ESCAPE '!'"
            )
            rows = cur.fetchall()
    except LabConfigMissing as exc:
        raise _acl_admin_missing("查看账号") from exc
    order_idx = {n: i for i, n in enumerate(ACCOUNT_ORDER)}
    rows_sorted = sorted(rows, key=lambda r: (order_idx.get(r["u"], 99), 0 if r["h"] == "localhost" else 1, r["h"]))
    items = []
    for r in rows_sorted:
        items.append({
            "user": r["u"],
            "host": r["h"],
            "plugin": r["p"],
            "has_password": bool(int(r["has_pwd"] or 0)),
            "locked": bool(int(r["locked"] or 0)),
            "group": ACCOUNT_GROUP.get(r["u"], "lab"),
            "remark": ACCOUNT_REMARK.get(r["u"], ""),
        })
    business = [i for i in items if i["group"] == "business"]
    lab = [i for i in items if i["group"] == "lab"]
    return {
        "account_count": len({i["user"] for i in items}),
        "row_count": len(items),
        "items": items,
        "business": business,
        "lab": lab,
        "note": "只返回是否存在口令，不返回口令哈希；rdg_lab_demo 初始仅 USAGE",
        "duration_ms": _duration_ms(t0),
    }


def acl_grants(user: str | None = None, host: str | None = None) -> dict:
    t0 = time.perf_counter()
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT user AS u, host AS h FROM mysql.user WHERE user LIKE 'rdg!_%' ESCAPE '!' ORDER BY user, host")
            all_targets = [(r["u"], r["h"]) for r in cur.fetchall()]
            if user:
                if user not in ACCOUNT_WHITELIST:
                    raise HTTPException(status_code=400, detail="账号不在白名单内")
                h = host or "localhost"
                if h not in ("localhost", "%") or (user, h) not in all_targets:
                    raise HTTPException(status_code=400, detail="账号不在白名单内")
                targets = [(user, h)]
            else:
                targets = all_targets
            accounts = []
            total_lines = 0
            for u, h in targets:
                lines = _grants_for(cur, u, h)
                total_lines += len(lines)
                accounts.append({
                    "user": u,
                    "host": h,
                    "line_count": len(lines),
                    "object_grant_count": sum(1 for ln in lines if not ln.startswith("GRANT USAGE ON *.*")),
                    "grants": lines,
                    "has_sys_user": any("sys_user" in ln for ln in lines),
                    "has_lab_acl_demo": any("lab_acl_demo" in ln for ln in lines),
                })
    except LabConfigMissing as exc:
        raise _acl_admin_missing("查看授权") from exc
    return {"accounts": accounts, "total_lines": total_lines, "duration_ms": _duration_ms(t0)}


def acl_probe() -> dict:
    """用 rdg_lab_demo 连接读 research_data_guard.lab_acl_demo；返回授权状态或 1142 证据。"""
    try:
        with demo_conn() as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT * FROM research_data_guard.lab_acl_demo ORDER BY id")
                rows = cur.fetchall()
                return {
                    "authorized": True, "errno": 0, "sqlstate": None, "sqlstate_source": None,
                    "message": None, "row_count": len(rows), "rows": _jsonable(rows),
                }
            except pymysql.err.MySQLError as exc:
                errno = int(exc.args[0]) if exc.args else 0
                msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
                return {
                    "authorized": False, "errno": errno, "sqlstate": sqlstate_of(errno),
                    "sqlstate_source": "errno_map", "message": msg, "row_count": 0, "rows": [],
                }
    except LabConfigMissing:
        raise
    except pymysql.err.MySQLError as exc:
        errno = int(exc.args[0]) if exc.args else 1045
        msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
        return {
            "authorized": False, "errno": errno, "sqlstate": sqlstate_of(errno),
            "sqlstate_source": "errno_map", "message": msg, "row_count": 0, "rows": [],
        }


def acl_grant(db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute(GRANT_STATEMENT)
            conn.commit()
            grants = _grants_for(cur, "rdg_lab_demo", "localhost")
    except LabConfigMissing as exc:
        raise _acl_admin_missing("执行授权演示") from exc
    probe = acl_probe()
    audit_safe(db, operator_id, "acl", 0, "lab_acl_grant", {
        "grantee": "rdg_lab_demo@localhost", "object": "lab_acl_demo", "priv": "SELECT",
    })
    return {
        "statement": GRANT_STATEMENT, "granted": True, "grants": grants, "probe": probe,
        "duration_ms": _duration_ms(t0),
    }


def acl_revoke(db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            try:
                cur.execute(REVOKE_STATEMENT)
                conn.commit()
            except pymysql.err.MySQLError as exc:
                if exc.args and int(exc.args[0]) in (1141, 1147):
                    raise HTTPException(status_code=409, detail="该授权当前不存在（可能已回收），无需重复回收") from exc
                raise
            grants = _grants_for(cur, "rdg_lab_demo", "localhost")
    except LabConfigMissing as exc:
        raise _acl_admin_missing("执行授权演示") from exc
    probe = acl_probe()
    audit_safe(db, operator_id, "acl", 0, "lab_acl_revoke", {
        "grantee": "rdg_lab_demo@localhost", "object": "lab_acl_demo", "priv": "SELECT",
    })
    return {
        "statement": REVOKE_STATEMENT, "revoked": True, "grants": grants, "probe": probe,
        "duration_ms": _duration_ms(t0),
    }


def acl_test() -> dict:
    t0 = time.perf_counter()
    try:
        probe = acl_probe()
    except LabConfigMissing as exc:
        raise HTTPException(status_code=503, detail="未配置 LAB_DEMO_DATABASE_URL，无法执行未授权探测") from exc
    probe["account"] = "rdg_lab_demo@localhost"
    probe["object"] = "lab_acl_demo"
    probe["duration_ms"] = _duration_ms(t0)
    return probe


def acl_ai_readonly_check() -> dict:
    """P1-4：用 rdg_ai_ro 读 sys_user → 预期 1142（AI 无法触达口令哈希）。"""
    t0 = time.perf_counter()
    sql = "SELECT user_id FROM sys_user LIMIT 1"
    errno = 0
    msg: str | None = None
    try:
        with readonly_engine.connect() as conn:
            conn.execute(text(sql))
    except Exception as exc:  # noqa: BLE001
        orig = getattr(exc, "orig", None)
        args = getattr(orig, "args", None) if orig is not None else None
        if args:
            try:
                errno = int(args[0])
            except (TypeError, ValueError):
                errno = 0
            msg = str(args[1]) if len(args) > 1 else str(args[0])
        else:
            msg = redact(str(exc))[:200]
    return {
        "account": "rdg_ai_ro",
        "sql": sql,
        "denied": errno == 1142,
        "errno": errno,
        "sqlstate": sqlstate_of(errno) if errno else None,
        "sqlstate_source": "errno_map",
        "message": msg,
        "scope": "AI 分析走 rdg_ai_ro，28 项白名单不含 sys_user（无法读口令哈希）",
        "duration_ms": _duration_ms(t0),
    }


# ============================================================
# 9. Tab g 并发控制实验
# ============================================================
def _reset_lock_demo() -> None:
    with app_conn(autocommit=True) as conn:
        cur = conn.cursor()
        cur.execute("UPDATE lab_lock_demo SET balance = 100 WHERE id IN (1, 2)")


def _read_balance(row_id: int = 1) -> int:
    with app_conn(autocommit=True) as conn:
        cur = conn.cursor()
        cur.execute("SELECT balance FROM lab_lock_demo WHERE id = %s", (row_id,))
        r = cur.fetchone()
        return int(r["balance"]) if r else -1


def _scenario_1() -> dict:
    """FOR UPDATE 阻塞时序：A 持锁 1.5s，B 被阻塞等待约 1.3s。"""
    t0 = time.perf_counter()
    events: list[dict] = []
    ev_lock = threading.Lock()

    def ev(conn_name: str, action: str, note: str = "") -> None:
        with ev_lock:
            events.append({"t_ms": _duration_ms(t0), "conn": conn_name, "action": action, "note": note})

    a_locked = threading.Event()

    def thread_a() -> None:
        try:
            with app_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                cur.execute("SELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE")
                cur.fetchone()
                ev("A", "BEGIN; SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE", "获得行锁并保持")
                a_locked.set()
                time.sleep(1.5)
                cur.execute("COMMIT")
                ev("A", "COMMIT", "释放锁")
        except Exception as exc:  # noqa: BLE001
            ev("A", "ERROR", redact(str(exc))[:100])
            a_locked.set()

    ta = threading.Thread(target=thread_a, daemon=True)
    ta.start()
    a_locked.wait(timeout=5)
    time.sleep(0.2)

    b_info: dict[str, Any] = {}

    def thread_b() -> None:
        try:
            with app_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                ev("B", "UPDATE lab_lock_demo SET balance=balance+10 WHERE id=1", "被阻塞等待")
                tb = time.perf_counter()
                cur.execute("UPDATE lab_lock_demo SET balance = balance + 10 WHERE id = 1")
                affected = int(cur.rowcount)
                cur.execute("COMMIT")
                b_info["waited_ms"] = _duration_ms(tb)
                b_info["affected_rows"] = affected
                ev("B", "COMMIT", f"affected_rows={affected} 完成")
        except Exception as exc:  # noqa: BLE001
            b_info["error"] = redact(str(exc))[:120]
            b_info["waited_ms"] = 0
            ev("B", "ERROR", b_info["error"])

    tb = threading.Thread(target=thread_b, daemon=True)
    tb.start()
    tb.join(timeout=15)
    ta.join(timeout=5)
    final_balance = _read_balance(1)
    waited = int(b_info.get("waited_ms", 0))
    passed = waited >= 1000 and final_balance == 110 and b_info.get("affected_rows") == 1 and not b_info.get("error")
    results = [
        {"conn": "A", "sql": "BEGIN; SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE; COMMIT",
         "errno": 0, "sqlstate": None, "message": None, "affected_rows": 0, "duration_ms": 1500},
        {"conn": "B", "sql": "BEGIN; UPDATE lab_lock_demo SET balance=balance+10 WHERE id=1; COMMIT",
         "errno": 0 if not b_info.get("error") else 1, "sqlstate": None if not b_info.get("error") else "HY000",
         "message": b_info.get("error"), "affected_rows": int(b_info.get("affected_rows", 0)), "duration_ms": waited},
    ]
    return {
        "scenario": 1,
        "title": "FOR UPDATE 阻塞时序",
        "initial": {"id": 1, "balance": 100},
        "events": events,
        "waited_ms": waited,
        "results": results,
        "final": {"id": 1, "balance": final_balance},
        "expect": {"final_balance": 110, "min_waited_ms": 1000},
        "pass": passed,
        "rounds": None,
        "isolation": "REPEATABLE-READ",
        "note": "仅写 lab_lock_demo；不触碰 dataset_version 等业务表",
        "duration_ms": _duration_ms(t0),
    }


def _scenario_2() -> dict:
    """NOWAIT 立即失败（3572）；A 提交后 B 重试成功。"""
    t0 = time.perf_counter()
    events: list[dict] = []
    ev_lock = threading.Lock()

    def ev(conn_name: str, action: str, note: str = "") -> None:
        with ev_lock:
            events.append({"t_ms": _duration_ms(t0), "conn": conn_name, "action": action, "note": note})

    a_locked = threading.Event()
    a_done = threading.Event()

    def thread_a() -> None:
        try:
            with app_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                cur.execute("SELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE")
                cur.fetchone()
                ev("A", "BEGIN; SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE", "获得行锁并保持 1.0s")
                a_locked.set()
                time.sleep(1.0)
                cur.execute("COMMIT")
                ev("A", "COMMIT", "释放锁")
        except Exception as exc:  # noqa: BLE001
            ev("A", "ERROR", redact(str(exc))[:100])
            a_locked.set()
        finally:
            a_done.set()

    ta = threading.Thread(target=thread_a, daemon=True)
    ta.start()
    a_locked.wait(timeout=5)
    time.sleep(0.2)

    first: dict[str, Any] = {"errno": 0, "message": None, "duration_ms": 0}
    retry: dict[str, Any] = {"ok": False, "balance": None, "duration_ms": 0}

    def thread_b() -> None:
        try:
            with app_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                tb = time.perf_counter()
                try:
                    cur.execute("SELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE NOWAIT")
                    cur.fetchone()
                    first["errno"] = 0
                except pymysql.err.MySQLError as exc:
                    first["errno"] = int(exc.args[0]) if exc.args else 0
                    first["message"] = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
                first["duration_ms"] = _duration_ms(tb)
                conn.rollback()
                ev("B", "SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE NOWAIT",
                   f"errno={first['errno']}（{first['duration_ms']} ms）")
            # 等 A 提交后重试
            a_done.wait(timeout=5)
            with app_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                tb2 = time.perf_counter()
                try:
                    cur.execute("SELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE")
                    r = cur.fetchone()
                    retry["ok"] = True
                    retry["balance"] = int(r["balance"]) if r else None
                except pymysql.err.MySQLError as exc:
                    retry["ok"] = False
                    retry["message"] = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
                retry["duration_ms"] = _duration_ms(tb2)
                conn.rollback()
                ev("B", "SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE（重试）",
                   f"balance={retry.get('balance')}")
        except Exception as exc:  # noqa: BLE001
            first["message"] = first.get("message") or redact(str(exc))[:120]
            ev("B", "ERROR", redact(str(exc))[:100])

    tb = threading.Thread(target=thread_b, daemon=True)
    tb.start()
    tb.join(timeout=15)
    ta.join(timeout=5)
    final_balance = _read_balance(1)
    first_ms = int(first.get("duration_ms", 0))
    passed = (
        int(first.get("errno", 0)) == 3572 and first_ms < 200 and bool(retry.get("ok"))
        and final_balance == 100
    )
    return {
        "scenario": 2,
        "title": "NOWAIT 立即失败（3572）",
        "initial": {"id": 1, "balance": 100},
        "events": events,
        "first": {
            "errno": int(first.get("errno", 0)),
            "sqlstate": sqlstate_of(int(first.get("errno", 0))) if first.get("errno") else None,
            "sqlstate_source": "errno_map",
            "message": first.get("message"),
            "duration_ms": first_ms,
        },
        "first_duration_ms": first_ms,
        "retry": retry,
        "results": [
            {"conn": "A", "sql": "SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE; COMMIT",
             "errno": 0, "sqlstate": None, "message": None, "affected_rows": 0, "duration_ms": 1000},
            {"conn": "B", "sql": "SELECT balance FROM lab_lock_demo WHERE id=1 FOR UPDATE NOWAIT",
             "errno": int(first.get("errno", 0)), "sqlstate": sqlstate_of(int(first.get("errno", 0))) if first.get("errno") else None,
             "message": first.get("message"), "affected_rows": 0, "duration_ms": first_ms},
        ],
        "final": {"id": 1, "balance": final_balance},
        "expect": {"first_errno": 3572, "final_balance": 100},
        "pass": passed,
        "rounds": None,
        "isolation": "REPEATABLE-READ",
        "note": "仅写 lab_lock_demo；A 持锁 1.0s，B NOWAIT 立即报 3572 后重试成功",
        "duration_ms": _duration_ms(t0),
    }


def _concurrency_round(mode: str, round_no: int, t0: float, ev: Any) -> dict:
    _reset_lock_demo()
    barrier = threading.Barrier(2)
    errors: list[str] = []
    results: list[dict] = []
    res_lock = threading.Lock()
    select_sql = (
        "SELECT balance FROM lab_lock_demo WHERE id = 1 FOR UPDATE"
        if mode == "for_update" else
        "SELECT balance FROM lab_lock_demo WHERE id = 1"
    )

    def worker(idx: int) -> None:
        try:
            with app_conn() as conn:
                cur = conn.cursor()
                barrier.wait(timeout=5)
                tw = time.perf_counter()
                cur.execute("BEGIN")
                cur.execute(select_sql)
                row = cur.fetchone()
                bal = int(row["balance"]) if row else -1
                ev(f"R{round_no}-T{idx}", select_sql, f"读到余额 {bal}", round_no)
                time.sleep(0.15)
                cur.execute("UPDATE lab_lock_demo SET balance = %s WHERE id = 1", (bal + 10,))
                cur.execute("COMMIT")
                ev(f"R{round_no}-T{idx}", "UPDATE lab_lock_demo SET balance = %s WHERE id = 1; COMMIT",
                   f"写入 {bal + 10} 并提交", round_no)
                with res_lock:
                    results.append({
                        "conn": f"T{idx}", "read_balance": bal, "write_balance": bal + 10,
                        "errno": 0, "sqlstate": None, "message": None, "duration_ms": _duration_ms(tw),
                    })
        except threading.BrokenBarrierError:
            with res_lock:
                errors.append(f"T{idx}: barrier 超时")
        except Exception as exc:  # noqa: BLE001
            with res_lock:
                errors.append(f"T{idx}: {redact(str(exc))[:120]}")

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    final = _read_balance(1)
    results.sort(key=lambda r: r["conn"])
    return {
        "round": round_no,
        "mode": mode,
        "sql": select_sql,
        "final": final,
        "errors": errors,
        "results": results,
    }


def _scenario_3() -> dict:
    """丢失更新 vs 串行化：无锁终值 110，FOR UPDATE 终值 120。"""
    t0 = time.perf_counter()
    events: list[dict] = []
    ev_lock = threading.Lock()

    def ev(conn_name: str, action: str, note: str, round_no: int) -> None:
        with ev_lock:
            events.append({"t_ms": _duration_ms(t0), "conn": conn_name, "action": action, "note": note, "round": round_no})

    r1 = _concurrency_round("no_lock", 1, t0, ev)
    r2 = _concurrency_round("for_update", 2, t0, ev)
    final_balance = r2["final"]
    passed = r1["final"] == 110 and r2["final"] == 120 and not r1["errors"] and not r2["errors"]
    return {
        "scenario": 3,
        "title": "丢失更新 vs 串行化（FOR UPDATE）",
        "initial": {"id": 1, "balance": 100},
        "events": events,
        "rounds": [r1, r2],
        "results": [
            {"round": 1, "mode": "no_lock", "final": r1["final"]},
            {"round": 2, "mode": "for_update", "final": r2["final"]},
        ],
        "final": {"id": 1, "balance": final_balance},
        "expect": {"no_lock": 110, "for_update": 120},
        "pass": passed,
        "isolation": "REPEATABLE-READ",
        "note": "两轮各自重置为 100；无锁轮两线程同读 100 → 终值 110（丢失更新）；FOR UPDATE 轮串行化 → 终值 120",
        "duration_ms": _duration_ms(t0),
    }


def run_concurrency(scenario: int, db: Any, operator_id: int) -> dict:
    if maintenance.is_set():
        raise HTTPException(status_code=409, detail="实验中心正在执行恢复，请稍后重试")
    if not CONCURRENCY_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="并发演示正在执行，请稍后再试")
    try:
        _reset_lock_demo()
        try:
            fn = {1: _scenario_1, 2: _scenario_2, 3: _scenario_3}[int(scenario)]
            res = fn()
        except HTTPException:
            raise
        except pymysql.err.MySQLError as exc:
            raise HTTPException(status_code=503, detail=f"并发演示失败：{redact(str(exc))[:160]}") from exc
    finally:
        try:
            _reset_lock_demo()
        except Exception:  # noqa: BLE001
            logger.exception("并发演示后重置 lab_lock_demo 失败")
        CONCURRENCY_LOCK.release()
    final_bal = res.get("final", {}).get("balance") if isinstance(res.get("final"), dict) else None
    audit_safe(db, operator_id, "lab", 0, "lab_concurrency_run", {
        "scenario": int(scenario), "waited_ms": res.get("waited_ms"), "final": final_bal, "pass": res.get("pass"),
    })
    return res


# ============================================================
# 10. Tab h 创新点
# ============================================================
def _readonly_grant_stats() -> tuple[int, int]:
    """返回 rdg_ai_ro@localhost 的（对象级 SELECT 数，SHOW GRANTS 总行数）。

    实测 28 行 = 1 条 `GRANT USAGE ON *.*` + 27 条表/视图级 SELECT；
    界面「N 项表 / 视图白名单」应取对象数 27，而非含 USAGE 的行数 28。
    """
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            cur.execute("SHOW GRANTS FOR 'rdg_ai_ro'@'localhost'")
            rows = [str(next(iter(r.values()))) for r in cur.fetchall()]
    except Exception:  # noqa: BLE001 admin 不可用时不让 /lab 整页失败
        logger.warning("rdg_ai_ro 授权统计失败，使用默认口径 27/28", exc_info=True)
        return 27, 28
    return sum(1 for g in rows if "SELECT" in g and "GRANT USAGE" not in g), len(rows)


def get_innovations() -> dict:
    t0 = time.perf_counter()
    with app_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) AS total, "
            "       SUM(CASE WHEN password LIKE %s THEN 1 ELSE 0 END) AS bcrypt_count, "
            "       MIN(CHAR_LENGTH(password)) AS min_len, MAX(CHAR_LENGTH(password)) AS max_len "
            "  FROM sys_user",
            ("$2b$%",),
        )
        row = cur.fetchone()
    total = int(row["total"] or 0)
    bcrypt_count = int(row["bcrypt_count"] or 0)
    readonly_objects, readonly_rows = _readonly_grant_stats()
    return {
        "ai": {
            "mode": "deepseek+rule-fallback",
            "model": settings.DEEPSEEK_MODEL,
            "api_key_configured": bool((settings.DEEPSEEK_API_KEY or "").strip()),
            "fallback_enabled": True,
            "readonly_account": "rdg_ai_ro",
            "readonly_object_count": readonly_objects,
            "readonly_grant_rows": readonly_rows,
            "readonly_excludes": ["sys_user"],
            "entry_route": "/ai",
            "endpoints": {
                "text_to_sql": "POST /api/v1/ai/text-to-sql",
                "report": "POST /api/v1/ai/quality-report",
            },
            "examples": [
                "V1.2 的质检分数是多少，哪些样本不合格？",
                "对比实验 1 与实验 2 的 mAP50 提升",
                "哪些异常属于 range/class_imbalance 规则？",
            ],
            "note": "无 DEEPSEEK_API_KEY 时走本地规则化 Text-to-SQL 兜底（不返回 500）",
        },
        "password": {
            "algorithm": "bcrypt",
            "prefix": "$2b$",
            "cost": 12,
            "hash_length": 60,
            "salt": "per-row random（bcrypt.gensalt() 默认 cost 12）",
            "user_total": total,
            "bcrypt_count": bcrypt_count,
            "all_bcrypt": bcrypt_count == total and total > 0,
            "min_len": int(row["min_len"] or 0),
            "max_len": int(row["max_len"] or 0),
            "sample_pattern": "$2b$12$" + "•" * 53,
            "irreversible": True,
        },
        "change_password": {"path": "POST /api/v1/auth/change-password", "self_only": True},
        "reset_password": {"path": "POST /api/v1/auth/users/{user_id}/reset-password", "admin_only": True},
        "jwt_note": (
            "JWT 无状态：改密/重置后已签发的 token 在 "
            f"ACCESS_TOKEN_EXPIRE_MINUTES={settings.ACCESS_TOKEN_EXPIRE_MINUTES} 分钟内仍有效（已知限制）"
        ),
        "duration_ms": _duration_ms(t0),
    }


# ============================================================
# 11. 演示复位（N4）
# ============================================================
def reset_demo(db: Any, operator_id: int) -> dict:
    t0 = time.perf_counter()
    if not (settings.LAB_ADMIN_DATABASE_URL or "").strip():
        raise LabConfigMissing("LAB_ADMIN_DATABASE_URL")
    with app_conn() as conn:
        cur = conn.cursor()
        # 6 张 lab_* 复位（不 DROP/ALTER；不删审计与备份台账）
        cur.execute("DELETE FROM lab_ref_child WHERE cid NOT IN (1, 2)")
        cur.execute("DELETE FROM lab_ref_parent WHERE pid NOT IN (1, 2, 3)")
        cur.executemany(
            "INSERT INTO lab_ref_parent (pid, name) VALUES (%s, %s) ON DUPLICATE KEY UPDATE name = VALUES(name)",
            REF_PARENT_SEED,
        )
        cur.executemany(
            "INSERT INTO lab_ref_child (cid, pid) VALUES (%s, %s) ON DUPLICATE KEY UPDATE pid = VALUES(pid)",
            REF_CHILD_SEED,
        )
        cur.execute("DELETE FROM lab_view_dataset WHERE id NOT IN (1, 2, 3)")
        cur.executemany(
            "INSERT INTO lab_view_dataset (id, dataset_code, name, description) VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE dataset_code = VALUES(dataset_code), name = VALUES(name), description = VALUES(description)",
            [(i, code, name, desc) for i, (code, name, desc) in VIEW_SEED.items()],
        )
        cur.execute("DELETE FROM lab_acl_demo WHERE id NOT IN (1, 2)")
        cur.executemany(
            "INSERT INTO lab_acl_demo (id, item, note) VALUES (%s, %s, %s) "
            "ON DUPLICATE KEY UPDATE item = VALUES(item), note = VALUES(note)",
            ACL_SEED,
        )
        cur.execute("DELETE FROM lab_lock_demo WHERE id NOT IN (1, 2)")
        cur.executemany(
            "INSERT INTO lab_lock_demo (id, holder, balance) VALUES (%s, %s, %s) "
            "ON DUPLICATE KEY UPDATE holder = VALUES(holder), balance = VALUES(balance)",
            LOCK_SEED,
        )
        lab_cities.seed()
        conn.commit()
        tables: dict[str, int] = {}
        for t in ("lab_view_dataset", "lab_hash_demo", "lab_ref_parent", "lab_ref_child", "lab_acl_demo", "lab_lock_demo"):
            cur.execute(f"SELECT COUNT(*) AS c FROM `{t}`")
            tables[t] = int(cur.fetchone()["c"])

    revoked = False
    already = False
    try:
        with admin_conn() as conn:
            cur = conn.cursor()
            try:
                cur.execute(REVOKE_STATEMENT)
                conn.commit()
                revoked = True
            except pymysql.err.MySQLError as exc:
                if exc.args and int(exc.args[0]) in (1141, 1147):
                    already = True
                else:
                    raise
    except LabConfigMissing as exc:
        raise LabConfigMissing(exc.attr) from exc

    audit_safe(db, operator_id, "lab", 0, "lab_reset_demo", {"tables": tables, "revoked": revoked or already})
    return {
        "tables": tables,
        "revoked": revoked,
        "revoked_already": already,
        "duration_ms": _duration_ms(t0),
    }


# ============================================================
# 12. 定时备份调度（lifespan 守护线程；单实例假设）
# ============================================================
_scheduler_stop: threading.Event | None = None
_scheduler_thread: threading.Thread | None = None


def scheduler_status() -> dict:
    disabled = os.getenv("RDG_DISABLE_SCHEDULER") == "1" or not settings.LAB_SCHEDULER_ENABLED
    return {
        "enabled": not disabled,
        "thread_alive": bool(_scheduler_thread is not None and _scheduler_thread.is_alive()),
        "poll_seconds": max(5, int(settings.LAB_SCHEDULER_POLL_SECONDS)),
        "api_disabled": disabled,
    }


def start_scheduler() -> threading.Event | None:
    global _scheduler_stop, _scheduler_thread
    if os.getenv("RDG_DISABLE_SCHEDULER") == "1" or not settings.LAB_SCHEDULER_ENABLED:
        logger.info("实验中心定时备份调度未启用（RDG_DISABLE_SCHEDULER=1 或配置关闭）")
        return None
    stop = threading.Event()
    t = threading.Thread(target=scheduler_loop, args=(stop,), name="rdg-lab-scheduler", daemon=True)
    t.start()
    _scheduler_stop = stop
    _scheduler_thread = t
    logger.info("实验中心定时备份调度已启动 name=%s poll=%ss", t.name, max(5, int(settings.LAB_SCHEDULER_POLL_SECONDS)))
    return stop


def stop_scheduler(stop: threading.Event | None) -> None:
    global _scheduler_stop, _scheduler_thread
    if stop is not None:
        stop.set()
    _scheduler_stop = None
    _scheduler_thread = None


def scheduler_loop(stop: threading.Event) -> None:
    # 启动后等 10s 再首次轮询，避免 uvicorn --reload 刚起来就查库
    if stop.wait(10):
        return
    while not stop.is_set():
        try:
            tick_locked()
        except Exception as exc:  # noqa: BLE001 任何异常都不许杀死线程
            logger.exception("实验中心调度 tick 异常: %s", redact(str(exc))[:200])
        if stop.wait(max(5, int(settings.LAB_SCHEDULER_POLL_SECONDS))):
            return


def tick_locked() -> None:
    """一次调度轮询：到期（next_run_at <= NOW）则条件抢占并执行备份。"""
    db = SessionLocal()
    try:
        row = db.execute(
            text("SELECT enabled, next_run_at, interval_hours, daily_time, keep_n FROM backup_schedule WHERE id = 1")
        ).mappings().first()
        if not row or not int(row["enabled"] or 0) or row["next_run_at"] is None:
            return
        now = db.execute(text("SELECT NOW()")).scalar()
        if row["next_run_at"] > now:
            return
        if maintenance.is_set() or not BACKUP_LOCK.acquire(blocking=False):
            return
        try:
            daily = _fmt_time(row["daily_time"])
            if daily:
                sql = text(
                    "UPDATE backup_schedule SET next_run_at = IF(TIMESTAMP(CURDATE(), :t) > NOW(), "
                    "  TIMESTAMP(CURDATE(), :t), TIMESTAMP(CURDATE() + INTERVAL 1 DAY, :t)), updated_at = NOW() "
                    " WHERE id = 1 AND enabled = 1 AND next_run_at = :old AND next_run_at <= NOW()"
                )
                params = {"t": daily, "old": row["next_run_at"]}
            else:
                sql = text(
                    "UPDATE backup_schedule SET next_run_at = NOW() + INTERVAL :h HOUR, updated_at = NOW() "
                    " WHERE id = 1 AND enabled = 1 AND next_run_at = :old AND next_run_at <= NOW()"
                )
                params = {"h": int(row["interval_hours"]), "old": row["next_run_at"]}
            claimed = db.execute(sql, params).rowcount
            db.commit()
            if claimed != 1:
                return
            res = None
            try:
                res = _run_dump("schedule", None)
            except LabOpError as exc:
                logger.warning("定时备份失败: %s", redact(exc.message)[:200])
            except Exception:  # noqa: BLE001
                logger.exception("定时备份异常")
            db.execute(text("UPDATE backup_schedule SET last_run_at = NOW(), updated_at = NOW() WHERE id = 1"))
            db.commit()
            if res:
                keep = int(row["keep_n"] or settings.BACKUP_KEEP_N)
                try:
                    pruned = _prune_candidates(keep)
                    logger.info("定时备份完成 backup_id=%s size=%s pruned=%s",
                                res.get("backup_id"), res.get("file_size"), len(pruned["deleted"]))
                except Exception:  # noqa: BLE001
                    logger.exception("定时备份后清理失败")
        finally:
            BACKUP_LOCK.release()
    finally:
        db.close()
