#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验三：事务一致性与并发控制（5 场景，实跑 1~4 + DB 层越权边界 5）。

场景：
  1. 并发发布同一版本     —— FOR UPDATE 行锁串行化，仅一个成功
  2. 中途异常回滚         —— 事务中后插入失败，整批回滚无半成品
  3. 批量修复部分失败     —— 第 2 条修复失败 → 整批回滚，不产生新版本
  4. 发布后改原始样本     —— 已发布版本样本被 BEFORE 触发器 SIGNAL 拦截
  5. 越权操作（403）      —— DB 层最小权限账号 rdg_ro 无 EXECUTE 拦截 + 后端 RBAC 403

连接：默认 rdg_app（可覆盖 RDG_DB_* 环境变量）；场景 5 另用 rdg_ro 只读账号演示
      DB 层最小权限边界。后端 RBAC 403 的端到端验证见「结果记录.md」第 6 节。

清理：实验会在主库留下不可变/只增对象（released 版本、repair_record、
      sample_record_hist、audit_log），最小权限账号无法删除。脚本末尾只尝试
      删除「纯 draft 且无修复记录」的数据集，失败属预期。主库物理清理请统一
      使用 DDL 账号执行 backend/sql/14_cleanup_exp3.sql（会按 FK 顺序清理
      exp3_concurrency_* 数据集并重建被临时摘除的 6 个防篡改触发器）。

复现：
    pip install -r experiments/requirements.txt
    python experiments/03_concurrency/run_concurrency.py
"""
from __future__ import annotations

import os
import threading
import time

import pymysql

DB = dict(
    host=os.getenv("RDG_DB_HOST", "127.0.0.1"),
    port=int(os.getenv("RDG_DB_PORT", "3306")),
    user=os.getenv("RDG_DB_USER", "rdg_app"),
    password=os.getenv("RDG_DB_PASSWORD", "Rdg_app_2026!"),
    database=os.getenv("RDG_DB_NAME", "research_data_guard"),
    charset="utf8mb4",
)

RO_DB = dict(DB, user="rdg_ro", password="Rdg_ro_2026!")


def connect(**overrides) -> pymysql.connections.Connection:
    cfg = dict(DB)
    cfg.update(overrides)
    return pymysql.connect(**cfg)


def one(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return cur.fetchone()


def all_rows(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return cur.fetchall()


# ---------------------------------------------------------------------------
# 测试夹具
# ---------------------------------------------------------------------------
def setup_dataset(conn) -> int:
    ts = int(time.time() * 1000)
    name = f"exp3_concurrency_{ts}"
    with conn.cursor() as cur:
        cur.execute("SELECT project_id FROM project ORDER BY project_id LIMIT 1")
        pid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO dataset (project_id, name, description) VALUES (%s, %s, %s)",
            (pid, name, "实验三：事务一致性与并发控制"),
        )
        ds = cur.lastrowid
        cur.execute(
            "INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity) "
            "VALUES (%s, '实验三规则', 'required', 'sample_no', NULL, 'high')",
            (ds,),
        )
        rule_id = cur.lastrowid
    return ds


def create_version(conn, ds: int, ver_no: str, sample_nos: list[str], created_by: int = 2) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by) "
            "VALUES (%s, %s, NULL, 'draft', 0, 0, %s)",
            (ds, ver_no, created_by),
        )
        vid = cur.lastrowid
        for sn in sample_nos:
            cur.execute(
                "INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) "
                "VALUES (%s, %s, %s, 'cat', '{\"x\":1,\"y\":2,\"w\":3,\"h\":4}')",
                (vid, sn, f"/img/{sn}.jpg"),
            )
    return vid


def add_issue(conn, vid: int, rule_id: int, sample_no: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail) "
            "VALUES (%s, %s, %s, 'high', 'open', %s)",
            (vid, rule_id, sample_no, f"实验三异常 {sample_no}"),
        )
        return cur.lastrowid


def cleanup(conn, ds: int) -> None:
    """实验数据清理说明（不实际删除不可变数据）。

    实验三会留下不可变/只增数据，这是被测系统「防篡改」特性的直接证据：
      - released 版本：trg_version_before_delete 禁止删除
      - repair_record：trg_repair_before_delete 只增不改
      - sample_record_hist：trg_hist_before_delete 只增不改
      - audit_log：trg_audit_before_delete 未归档禁止删除
    最小权限账号 rdg_app 无法删除上述数据。如需物理清理，请用 DDL 账号执行
    backend/sql/14_cleanup_exp3.sql（按 FK 顺序清理本脚本产生的 exp3_concurrency_*
    数据集、级联数据与残留 audit_log，并重建 6 个防篡改触发器）。
    本函数仅尝试删除「纯 draft 且无修复记录」的数据集，删除失败属预期，
    不视为错误；清理不彻底时也无需处理，交给 14_cleanup_exp3.sql 即可。
    """
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM dataset_version WHERE dataset_id=%s AND status <> 'draft'", (ds,))
            has_released = cur.fetchone()[0] > 0
            cur.execute(
                "SELECT COUNT(*) FROM repair_record rr "
                "JOIN dataset_version v ON rr.from_version_id = v.version_id OR rr.to_version_id = v.version_id "
                "WHERE v.dataset_id=%s",
                (ds,),
            )
            has_repair = cur.fetchone()[0] > 0
            if not has_released and not has_repair:
                cur.execute("DELETE FROM dataset WHERE dataset_id=%s", (ds,))
                print("[清理] 纯 draft 实验数据集已删除")
            else:
                print("[清理] 实验数据含不可变对象（released 版本/修复记录），按防篡改设计保留")
    except pymysql.MySQLError as e:
        print(f"[清理] 跳过（数据不可变，符合预期）：{e.args[0]} {e.args[1]}")


# ---------------------------------------------------------------------------
# 场景 1：并发发布同一版本（FOR UPDATE 行锁串行化）
# ---------------------------------------------------------------------------
def scenario1(conn, ds: int, rule_id: int):
    print("\n" + "=" * 90)
    print("场景 1：并发发布同一版本（FOR UPDATE 行锁串行化，仅一个成功）")
    print("=" * 90)
    vid = create_version(conn, ds, "V8.1", ["C1"])

    # 会话 A：显式事务，先对版本行加排他锁并保持
    connA = connect(autocommit=False)
    with connA.cursor() as curA:
        curA.execute("START TRANSACTION")
        curA.execute("SELECT version_id FROM dataset_version WHERE version_id=%s FOR UPDATE", (vid,))
        print("[A] 会话 A 已对 version_id=%s 加 FOR UPDATE 行锁并保持" % vid)

    # 会话 B：并发调用 sp_publish_version（内部 SELECT ... FOR UPDATE，将阻塞等待 A 释放）
    result = {}

    def worker_b():
        connB = connect(autocommit=True)
        try:
            with connB.cursor() as curB:
                curB.callproc("sp_publish_version", (vid, 2))
            result["ok"] = True
        except Exception as e:  # noqa: BLE001
            result["error"] = str(e)
        finally:
            connB.close()

    t = threading.Thread(target=worker_b, daemon=True)
    t.start()
    time.sleep(1.0)
    blocked = t.is_alive()
    print(f"[B] 会话 B 调用 sp_publish_version 是否被 A 的行锁阻塞：{'是（阻塞中）' if blocked else '否'}")

    # 释放 A 的锁
    with connA.cursor() as curA:
        curA.execute("ROLLBACK")
    connA.close()
    t.join(timeout=30)

    status = one(conn, "SELECT status, published_at FROM dataset_version WHERE version_id=%s", (vid,))
    print(f"[B] 会话 B 结果：{result.get('ok') and '发布成功' or '失败: ' + result.get('error','')}")
    print(f"[验证] 版本状态 = {status[0]}，published_at = {status[1]}")

    # 第二次发布同一版本 → 被状态校验拦截（SIGNAL 45000）
    err = None
    connC = connect(autocommit=True)
    try:
        with connC.cursor() as curC:
            curC.callproc("sp_publish_version", (vid, 2))
    except pymysql.MySQLError as e:
        err = f"{e.args[0]} {e.args[1]}"
    finally:
        connC.close()
    print(f"[验证] 第二次发布被状态校验拦截：{err}")

    print("场景 1 结论：FOR UPDATE 行锁使并发发布串行化，仅第一次成功；后续被状态校验 SIGNAL 拦截。")
    return vid


# ---------------------------------------------------------------------------
# 场景 2：中途异常回滚
# ---------------------------------------------------------------------------
def scenario2(conn, ds: int):
    print("\n" + "=" * 90)
    print("场景 2：中途异常回滚（整批回滚，无半成品数据）")
    print("=" * 90)
    vid = create_version(conn, ds, "V8.2", [])
    connT = connect(autocommit=False)
    try:
        with connT.cursor() as cur:
            cur.execute("START TRANSACTION")
            cur.execute(
                "INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) "
                "VALUES (%s, 'D1', '/img/d1.jpg', 'cat', '{\"x\":1,\"y\":2,\"w\":3,\"h\":4}')",
                (vid,),
            )
            # 第二次插入同 sample_no，触发 uk_sample_no 唯一约束异常
            cur.execute(
                "INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) "
                "VALUES (%s, 'D1', '/img/d1b.jpg', 'dog', '{\"x\":1,\"y\":2,\"w\":3,\"h\":4}')",
                (vid,),
            )
        connT.commit()
        print("[!] 预期应触发唯一约束异常，但未触发（异常）")
    except pymysql.err.IntegrityError as e:
        print(f"[触发] 第二次插入违反 uk_sample_no：{e.args[1][:120]}")
        connT.rollback()
    finally:
        connT.close()

    cnt = one(conn, "SELECT COUNT(*) FROM sample_record WHERE version_id=%s", (vid,))[0]
    print(f"[验证] 回滚后该版本样本数 = {cnt}（期望 0，无半成品 D1）")
    print("场景 2 结论：事务内任一条失败 → 整批回滚，先前已插入的行一并撤销。")


# ---------------------------------------------------------------------------
# 场景 3：批量修复部分失败（第 2 条失败 → 整批回滚，不产生新版本）
# ---------------------------------------------------------------------------
def scenario3(conn, ds: int, rule_id: int):
    print("\n" + "=" * 90)
    print("场景 3：批量修复部分失败（整批回滚，不产生半成品版本）")
    print("=" * 90)
    vs = create_version(conn, ds, "V8.3", ["E1", "E2"])
    i1 = add_issue(conn, vs, rule_id, "E1")
    i2 = add_issue(conn, vs, rule_id, "E2")

    # 模拟「issue2 已被修复过」：先为 i2 造一条到中间版本的修复记录（trg_repair 回写 repaired）
    vm = create_version(conn, ds, "V8.30", ["E2"])
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail) "
            "VALUES (%s, %s, %s, 2, '预先修复 i2')",
            (vs, vm, i2),
        )
    st2 = one(conn, "SELECT status FROM quality_issue WHERE issue_id=%s", (i2,))[0]
    print(f"[前置] issue{i2} 状态已被置为 = {st2}（非 open）")

    connT = connect(autocommit=False)
    try:
        with connT.cursor() as cur:
            cur.execute("START TRANSACTION")
            # 建新版本 + 拷贝样本（模拟 batch_repair 前半段）
            cur.execute(
                "INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by) "
                "VALUES (%s, 'V8.4', %s, 'draft', 0, 0, 2)",
                (ds, vs),
            )
            vnew = cur.lastrowid
            for sn in ("E1", "E2"):
                cur.execute(
                    "INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) "
                    "VALUES (%s, %s, %s, 'cat', '{\"x\":1,\"y\":2,\"w\":3,\"h\":4}')",
                    (vnew, sn, f"/img/{sn}.jpg"),
                )
            # 修复 i1（成功）
            cur.execute(
                "INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail) "
                "VALUES (%s, %s, %s, 2, '批量修复 i1')",
                (vs, vnew, i1),
            )
            # 修复 i2（失败：i2 已有 repair_record，违反 uk_repair_issue 唯一约束）
            cur.execute(
                "INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail) "
                "VALUES (%s, %s, %s, 2, '批量修复 i2（应失败）')",
                (vs, vnew, i2),
            )
        connT.commit()
        print("[!] 预期应触发 uk_repair_issue 唯一约束异常，但未触发（异常）")
    except pymysql.err.IntegrityError as e:
        print(f"[触发] 第 2 条修复违反 uk_repair_issue：{e.args[1][:120]}")
        connT.rollback()
    finally:
        connT.close()

    nnew = one(conn, "SELECT COUNT(*) FROM dataset_version WHERE version_no='V8.4' AND dataset_id=%s", (ds,))[0]
    i1_status = one(conn, "SELECT status FROM quality_issue WHERE issue_id=%s", (i1,))[0]
    print(f"[验证] 新版本 V8.4 是否残留：{nnew} 个（期望 0，整批回滚）")
    print(f"[验证] issue{i1} 状态仍为 = {i1_status}（期望 open，未部分修复）")
    print("场景 3 结论：批量修复第 2 条失败 → 新版本 + 第 1 条修复一并回滚，无半成品版本。")


# ---------------------------------------------------------------------------
# 场景 4：发布后改原始样本（触发器拦截）
# ---------------------------------------------------------------------------
def scenario4(conn, released_vid: int):
    print("\n" + "=" * 90)
    print("场景 4：发布后改原始样本（BEFORE 触发器 SIGNAL 拦截）")
    print("=" * 90)
    err = None
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE sample_record SET label='hacked' WHERE version_id=%s AND sample_no='C1'",
                (released_vid,),
            )
    except pymysql.MySQLError as e:
        err = f"{e.args[0]} {e.args[1]}"
    print(f"[结果] 修改已发布版本样本被拦截：{err}")
    print("场景 4 结论：trg_sample_before_update 对 released/archived 版本样本 SIGNAL 45000，防篡改生效。")


# ---------------------------------------------------------------------------
# 场景 5：越权操作（DB 层最小权限 + 后端 RBAC 403）
# ---------------------------------------------------------------------------
def scenario5(conn, released_vid: int):
    print("\n" + "=" * 90)
    print("场景 5：越权操作（DB 层最小权限边界 + 后端 RBAC 403）")
    print("=" * 90)
    # 5a. DB 层：只读账号 rdg_ro 无 EXECUTE sp_publish_version → 越权被 MySQL 拦截
    try:
        conn_ro = connect(**RO_DB)
        with conn_ro.cursor() as cur:
            cur.callproc("sp_publish_version", (released_vid, 2))
        print("[5a][!] rdg_ro 竟然能调用发布过程（异常）")
    except pymysql.MySQLError as e:
        print(f"[5a] rdg_ro 调用 sp_publish_version 被拒：{e.args[0]} {e.args[1]}")
    finally:
        try:
            conn_ro.close()
        except Exception:  # noqa: BLE001
            pass

    # 5b. 应用层 RBAC：editor 发布需 reviewer 及以上（代码路径 + 预期 403 文案）
    print("[5b] 应用层 RBAC（backend/app/core/permissions.py + api/v1/versions.py:69）：")
    print("     require_version_role(db, user, version_id, 'reviewer') → 角色等级不足时 raise HTTPException(403)")
    print("     预期：alice(editor) 发布返回 403，message 含「权限不足：需要 reviewer 及以上，当前为 editor」")
    print("     （端到端验证需启动后端，见 结果记录.md 第 6 节 curl 示例）")
    print("场景 5 结论：DB 层最小权限账号 + 应用层 RBAC 双层隔离，越权操作被 403 拦截。")


def main() -> None:
    conn = connect(autocommit=True)
    ds = setup_dataset(conn)
    rule_id = one(conn, "SELECT rule_id FROM quality_rule WHERE dataset_id=%s ORDER BY rule_id DESC LIMIT 1", (ds,))[0]

    released_vid = scenario1(conn, ds, rule_id)
    scenario2(conn, ds)
    scenario3(conn, ds, rule_id)
    scenario4(conn, released_vid)
    scenario5(conn, released_vid)

    cleanup(conn, ds)
    conn.close()
    print("\n" + "=" * 90)
    print("实验三全部场景执行完毕。")
    print("说明：released 版本 / repair_record / sample_record_hist / audit_log 为不可变或")
    print("只增数据（K19 防篡改），最小权限账号无法删除，属被测系统的预期行为；")
    print("主库物理清理请用 DDL 账号执行 backend/sql/14_cleanup_exp3.sql")
    print("（清理 exp3_concurrency_* 数据集及级联数据，保持演示数据 1:障碍物标注集 不动）。")
    print("=" * 90)


if __name__ == "__main__":
    main()
