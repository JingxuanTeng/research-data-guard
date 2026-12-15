#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验一：索引性能优化 —— 可复现执行器（建库 → 四档基准 → 回填执行计划）。

做的事：
  1. 以 DDL 账号执行 01_setup.sql（独立测试库 rdg_exp01，不污染业务库）；
  2. 载入 02_benchmark.sql 中的存储过程 sp_benchmark；
  3. 逐档调用 sp_benchmark(10000/100000/500000/1000000)：批量 INSERT...SELECT 造数 +
     对「全表扫描 / 复合索引 / 覆盖索引」各执行 3 次取最小耗时写入 idx_bench_result；
  4. 对每档三种查询补跑 EXPLAIN（type/key/Extra）与 EXPLAIN ANALYZE（实际扫描行数），
     回填 idx_bench_result 的 rows_examined / access_type / used_key / extra；
  5. 输出完整对比表，并把 EXPLAIN ANALYZE 原始输出落到 explain_analyze_output.txt。

依赖：pip install -r experiments/requirements.txt（pymysql）。
默认连接：root/123@127.0.0.1:3306（可用 EXP01_DB_* 环境变量覆盖）。
运行：
    python experiments/01_index_perf/run_benchmark.py
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pymysql

HERE = Path(__file__).resolve().parent

DB = dict(
    host=os.getenv("EXP01_DB_HOST", "127.0.0.1"),
    port=int(os.getenv("EXP01_DB_PORT", "3306")),
    user=os.getenv("EXP01_DB_USER", "root"),
    password=os.getenv("EXP01_DB_PASSWORD", "123"),
    charset="utf8mb4",
    autocommit=True,
)

SCALES = [
    (10000, "1w"),
    (100000, "10w"),
    (500000, "50w"),
    (1000000, "100w"),
]

# 三种待测查询（与 02_benchmark.sql 中计时循环完全一致）
QUERIES = {
    "full_scan": (
        "SELECT COUNT(*) FROM idx_bench IGNORE INDEX (idx_bench_comp, idx_bench_cover) "
        "WHERE version_id = 1 AND status = 'open' AND severity = 'high'"
    ),
    "composite": (
        "SELECT COUNT(*) FROM idx_bench "
        "WHERE version_id = 1 AND status = 'open' AND severity = 'high'"
    ),
    "covering": (
        "SELECT COUNT(*) FROM idx_bench WHERE label = 'car' AND is_valid = 1"
    ),
}


def strip_comment_lines(sql_text: str) -> str:
    """去掉整行 `--` 注释（保留语句内联注释与空行）。"""
    return "\n".join(ln for ln in sql_text.splitlines() if not ln.strip().startswith("--"))


def run_setup(conn: pymysql.connections.Connection) -> None:
    """执行 01_setup.sql（逐语句，去掉行注释）。"""
    raw = (HERE / "01_setup.sql").read_text(encoding="utf-8")
    cleaned = strip_comment_lines(raw)
    with conn.cursor() as cur:
        for stmt in cleaned.split(";"):
            s = stmt.strip()
            if s:
                cur.execute(s)
    print("[1/4] 01_setup.sql 已执行：rdg_exp01 库 + idx_bench/idx_bench_result/digits/两个索引")


def load_procedure(conn: pymysql.connections.Connection) -> None:
    """从 02_benchmark.sql 提取 sp_benchmark 的 CREATE PROCEDURE 并载入。"""
    raw = (HERE / "02_benchmark.sql").read_text(encoding="utf-8")
    cleaned = strip_comment_lines(raw)
    start = cleaned.index("CREATE PROCEDURE sp_benchmark")
    end = cleaned.index("\nEND //", start) + len("\nEND")
    proc_sql = cleaned[start:end]
    with conn.cursor() as cur:
        cur.execute("USE rdg_exp01")
        cur.execute("DROP PROCEDURE IF EXISTS sp_benchmark")
        cur.execute(proc_sql)
    print("[2/4] sp_benchmark 存储过程已载入 rdg_exp01")


def call_benchmark(conn: pymysql.connections.Connection, rows: int, tag: str) -> list[str]:
    """调用 sp_benchmark，返回结果集中的文本行（含造数耗时 note 与 EXPLAIN ANALYZE）。"""
    texts: list[str] = []
    with conn.cursor() as cur:
        cur.execute("CALL sp_benchmark(%s, %s)", (rows, tag))
        while True:
            try:
                rs = cur.fetchall()
            except Exception:
                rs = ()
            for row in rs or ():
                for cell in row:
                    if isinstance(cell, str):
                        texts.append(cell)
            if not cur.nextset():
                break
    return texts


def explain_rows(conn: pymysql.connections.Connection, sql: str) -> dict:
    """表格 FORM EXPLAIN：取 type / key / rows / Extra。"""
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute("EXPLAIN " + sql)
        row = cur.fetchone() or {}
    return {
        "type": row.get("type"),
        "key": row.get("key"),
        "rows": row.get("rows"),
        "extra": row.get("Extra"),
    }


def explain_analyze_rows(conn: pymysql.connections.Connection, sql: str) -> tuple[int, str]:
    """EXPLAIN ANALYZE：返回（实际扫描行数最大值, 原始文本）。"""
    with conn.cursor() as cur:
        cur.execute("EXPLAIN ANALYZE " + sql)
        lines = [r[0] for r in cur.fetchall()]
    text = "\n".join(lines)
    # 形如 (actual time=0.031..0.042 rows=10000 loops=1)，取所有节点中 rows*loops 最大值作为扫描规模；
    # 注意大行数时 EXPLAIN ANALYZE 会输出科学计数法（如 rows=1e+6），需按浮点解析
    max_rows = 0
    for m in re.finditer(r"rows=([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)\s+loops=(\d+)", text):
        max_rows = max(max_rows, int(round(float(m.group(1)))) * int(m.group(2)))
    return max_rows, text


def main() -> None:
    conn = pymysql.connect(**DB)
    try:
        run_setup(conn)
        load_procedure(conn)

        explain_dump: list[str] = []
        with conn.cursor() as cur:
            cur.execute("DELETE FROM idx_bench_result")

        for rows, tag in SCALES:
            with conn.cursor() as cur:
                cur.execute("SELECT IFNULL(MAX(run_id), 0) FROM idx_bench_result")
                before_id = cur.fetchone()[0]

            t0 = time.perf_counter()
            texts = call_benchmark(conn, rows, tag)
            wall = time.perf_counter() - t0

            note = next((t for t in texts if "造数完成" in t), "")
            print(f"\n[{tag}] sp_benchmark 完成（墙钟 {wall:.2f} s）{note}")

            with conn.cursor() as cur:
                cur.execute("USE rdg_exp01")

            # 回填三方案的执行计划字段 + 收集 EXPLAIN ANALYZE 原文
            for plan, sql in QUERIES.items():
                exp = explain_rows(conn, sql)
                actual_rows, analyze_text = explain_analyze_rows(conn, sql)
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE idx_bench_result SET rows_examined=%s, access_type=%s, "
                        "used_key=%s, extra=%s WHERE run_id > %s AND scale=%s AND plan_name=%s",
                        (actual_rows or exp["rows"], exp["type"], exp["key"], exp["extra"], before_id, tag, plan),
                    )
                explain_dump.append(
                    f"===== [{tag}] {plan} ====="
                    f"\nSQL: {sql}"
                    f"\nEXPLAIN: type={exp['type']} key={exp['key']} rows_est={exp['rows']} Extra={exp['extra']}"
                    f"\nEXPLAIN ANALYZE:\n{analyze_text}\n"
                )

        # 输出完整结果表
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT run_id, scale, plan_name, elapsed_ms, rows_examined, access_type, used_key, extra "
                "FROM idx_bench_result ORDER BY run_id"
            )
            rows = cur.fetchall()

        print("\n[3/4] 四档 × 三方案 实测结果（idx_bench_result）")
        print("-" * 132)
        print(f"{'run':>3} {'scale':<5} {'plan':<10} {'elapsed_ms':>12} {'rows_examined':>14} "
              f"{'type':<7} {'key':<16} {'extra'}")
        print("-" * 132)
        for r in rows:
            print(
                f"{r['run_id']:>3} {r['scale']:<5} {r['plan_name']:<10} {float(r['elapsed_ms']):>12.3f} "
                f"{r['rows_examined']:>14} {str(r['access_type']):<7} {str(r['used_key']):<16} {r['extra']}"
            )
        print("-" * 132)

        out_txt = HERE / "explain_analyze_output.txt"
        out_txt.write_text("\n".join(explain_dump), encoding="utf-8")
        print(f"[4/4] EXPLAIN ANALYZE 原文已写入：{out_txt}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
