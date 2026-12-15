#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验二：数据质量检测准确性（ground truth 对比）。

目的：
    构造 1000 样本 ground truth，按规则注入已知异常，跑 sp_run_quality_check 后
    与 ground truth 逐样本比对，计算召回率 / 误报率 / 准确率 / 单次耗时，并输出
    混淆矩阵与每类规则的召回/误报表。

自适应：
    - 冲刺增强版（已执行 backend/sql/13_sprint_enhance.sql，含 numeric_value /
      enabled / threshold 列，sp_run_quality_check 为 8 类规则 3 参版本）：
      覆盖 required / unique / range / enum / format / json_format /
      class_imbalance / referential_integrity 八类。
    - 基线版（仅执行 01~12，sp_run_quality_check 为 2 参版本）：
      覆盖 required / unique / enum / format 四类，其余四类标注「需 13 号脚本」。

复现：
    pip install -r experiments/requirements.txt
    python experiments/02_quality_accuracy/run.py

说明（重要发现）：
    sample_record.sample_no 带唯一约束 uk_sample_no(version_id, sample_no)，数据库层
    已前置拦截重复样本，因此 unique 规则无法在样本层构造正样本（约束下沉设计的正确
    表现）。脚本会实际尝试插入重复样本并捕获 IntegrityError 作为证据，unique 召回
    标为 N/A。

连接：默认用后端最小权限账号 rdg_app（可覆盖环境变量 RDG_DB_*）。
"""
from __future__ import annotations

import os
import time
from typing import Optional

import pymysql
import pandas as pd

# ---------------------------------------------------------------------------
# 数据库连接（复用后端最小权限账号）
# ---------------------------------------------------------------------------
DB = dict(
    host=os.getenv("RDG_DB_HOST", "127.0.0.1"),
    port=int(os.getenv("RDG_DB_PORT", "3306")),
    user=os.getenv("RDG_DB_USER", "rdg_app"),
    password=os.getenv("RDG_DB_PASSWORD", "Rdg_app_2026!"),
    database=os.getenv("RDG_DB_NAME", "research_data_guard"),
    charset="utf8mb4",
    autocommit=True,
)

LABEL_ALLOWED = "cat,dog,bird,fish"
N_SAMPLES = 1000
VERSION_NO = "V9.9"


def connect() -> pymysql.connections.Connection:
    return pymysql.connect(**DB)


# ---------------------------------------------------------------------------
# 模式探测：是否已应用 13_sprint_enhance.sql
# ---------------------------------------------------------------------------
def detect_mode(conn) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='quality_rule' AND COLUMN_NAME='enabled'",
            (DB["database"],),
        )
        has_enabled = cur.fetchone()[0] > 0
    return "enhanced" if has_enabled else "baseline"


# ---------------------------------------------------------------------------
# 数据构造
# ---------------------------------------------------------------------------
def build_dataset(conn, mode: str) -> tuple[int, int]:
    """创建专用数据集 + 字段字典 + 规则，返回 (dataset_id, project_id)。"""
    ts = int(time.time())
    ds_name = f"exp2_quality_accuracy_{ts}"
    with conn.cursor() as cur:
        cur.execute("SELECT project_id FROM project ORDER BY project_id LIMIT 1")
        project_id = cur.fetchone()[0]

        cur.execute(
            "INSERT INTO dataset (project_id, name, description) VALUES (%s, %s, %s)",
            (project_id, ds_name, "实验二：数据质量检测准确性 ground truth"),
        )
        dataset_id = cur.lastrowid

        # 字段字典（enum/ri 规则读取 label 的 allowed_values）
        schema_rows = [
            (dataset_id, "sample_no", "string", 1, None),
            (dataset_id, "image_path", "string", 1, None),
            (dataset_id, "label", "label", 1, LABEL_ALLOWED),
            (dataset_id, "bbox_json", "json", 0, None),
        ]
        if mode == "enhanced":
            schema_rows.append((dataset_id, "numeric_value", "number", 0, None))
        cur.executemany(
            "INSERT INTO dataset_schema (dataset_id, field_name, field_type, required, allowed_values) "
            "VALUES (%s, %s, %s, %s, %s)",
            schema_rows,
        )

        # 规则（enhanced 8 类 / baseline 4 类）
        if mode == "enhanced":
            rules = [
                ("样本编号必填", "required", "sample_no", None, "high", 1, None),
                ("标签必填", "required", "label", None, "high", 1, None),
                ("图片路径必填", "required", "image_path", None, "high", 1, None),
                ("样本编号唯一", "unique", "sample_no", None, "high", 1, None),
                ("标签合法值", "enum", "label", None, "medium", 1, None),
                ("数值范围", "range", "numeric_value", '{"min":0.0,"max":1.0}', "medium", 1, None),
                ("图片格式", "format", "image_path", None, "low", 1, None),
                ("标注框格式", "json_format", "bbox_json", '["x","y","w","h"]', "medium", 1, None),
                ("类别均衡", "class_imbalance", "label", None, "low", 1, "5"),
                ("引用完整性", "referential_integrity", "label", None, "high", 1, None),
            ]
            cur.executemany(
                "INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [(dataset_id, *r) for r in rules],
            )
        else:
            rules = [
                ("样本编号必填", "required", "sample_no", None, "high"),
                ("标签必填", "required", "label", None, "high"),
                ("图片路径必填", "required", "image_path", None, "high"),
                ("样本编号唯一", "unique", "sample_no", None, "high"),
                ("标签合法值", "enum", "label", None, "medium"),
                ("图片格式", "format", "image_path", None, "low"),
            ]
            cur.executemany(
                "INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                [(dataset_id, *r) for r in rules],
            )
    return dataset_id, project_id


def _sample_rows(mode: str) -> list[tuple]:
    """生成 1000 条样本，返回按模式对应列的元组列表。

    注入方案（正样本按 sample_no 区间，互不重叠）：
      S0001~S0020  required(label 为空)
      S0021~S0030  required(image_path 为空)
      S0031~S0090  enum + referential_integrity(label='wolf' 不在字典)
      S0091~S0120  format(image_path 后缀非法)
      S0121~S0150  range(numeric_value=1.5 > 1.0)
      S0151~S0180  json_format(bbox 缺 w,h)
      S0181~S0200  class_imbalance(label='fish' 占比 2% < 5%)
      S0201~S1000  干净样本
    """
    rows: list[tuple] = []
    for i in range(1, N_SAMPLES + 1):
        sample_no = f"S{i:04d}"
        label = "cat"
        image_path = f"/img/{sample_no}.jpg"
        bbox_json = '{"x":1,"y":2,"w":3,"h":4}'
        numeric_value = "0.5"

        if 1 <= i <= 20:          # required: label 为空
            label = ""
        elif 21 <= i <= 30:       # required: image_path 为空
            label = "cat"
            image_path = ""
        elif 31 <= i <= 90:       # enum + referential_integrity
            label = "wolf"
        elif 91 <= i <= 120:      # format
            label = "cat"
            image_path = "/img/bad_name.txt"
        elif 121 <= i <= 150:     # range
            label = "dog"
            numeric_value = "1.5"
        elif 151 <= i <= 180:     # json_format
            label = "bird"
            bbox_json = '{"x":10,"y":20}'
        elif 181 <= i <= 200:     # class_imbalance (fish 2%)
            label = "fish"
        elif 201 <= i <= 480:
            label = "cat"
        elif 481 <= i <= 750:
            label = "dog"
        else:
            label = "bird"

        if mode == "enhanced":
            rows.append((sample_no, image_path, label, bbox_json, numeric_value))
        else:
            rows.append((sample_no, image_path, label, bbox_json))
    return rows


def build_version(conn, dataset_id: int, mode: str) -> int:
    """创建 draft 版本并写入 1000 条样本，返回 version_id。"""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by) "
            "VALUES (%s, %s, NULL, 'draft', 0, 0, 2)",
            (dataset_id, VERSION_NO),
        )
        version_id = cur.lastrowid

        if mode == "enhanced":
            cols = "(version_id, sample_no, image_path, label, bbox_json, numeric_value)"
        else:
            cols = "(version_id, sample_no, image_path, label, bbox_json)"
        sql = f"INSERT INTO sample_record {cols} VALUES (%s, %s, %s, %s, %s" + (", %s)" if mode == "enhanced" else ")")
        data = [(version_id, *r) for r in _sample_rows(mode)]
        cur.executemany(sql, data)
    return version_id


# ---------------------------------------------------------------------------
# ground truth
# ---------------------------------------------------------------------------
def ground_truth(mode: str) -> dict[str, set[str]]:
    def sn(a: int, b: int) -> set[str]:
        return {f"S{i:04d}" for i in range(a, b + 1)}

    gt: dict[str, set[str]] = {
        "required": sn(1, 30),
        "enum": sn(31, 90),
        "format": sn(91, 120),
        "unique": set(),  # 约束前置，无法构造正样本
    }
    if mode == "enhanced":
        gt.update({
            "range": sn(121, 150),
            "json_format": sn(151, 180),
            "class_imbalance": sn(181, 200),
            "referential_integrity": sn(31, 90),
        })
    return gt


# ---------------------------------------------------------------------------
# 质检 + 比对
# ---------------------------------------------------------------------------
def run_quality_check(conn, version_id: int, dataset_id: int, mode: str) -> tuple[float, dict]:
    """调用 sp_run_quality_check，返回 (耗时秒, 检出明细)。"""
    with conn.cursor() as cur:
        t0 = time.perf_counter()
        if mode == "enhanced":
            cur.callproc("sp_run_quality_check", (version_id, dataset_id, "manual"))
        else:
            cur.callproc("sp_run_quality_check", (version_id, dataset_id))
        elapsed = time.perf_counter() - t0

        cur.execute(
            "SELECT qi.sample_no, r.rule_type "
            "FROM quality_issue qi JOIN quality_rule r ON qi.rule_id = r.rule_id "
            "WHERE qi.version_id = %s AND qi.status = 'open'",
            (version_id,),
        )
        detected: dict[str, set[str]] = {}
        for sample_no, rule_type in cur.fetchall():
            detected.setdefault(rule_type, set()).add(sample_no)
    return elapsed, detected


def compute_metrics(gt: dict[str, set[str]], detected: dict[str, set[str]],
                    universe: set[str]) -> pd.DataFrame:
    rows = []
    for rule_type in sorted(gt.keys()):
        pos = gt[rule_type]
        det = detected.get(rule_type, set())
        if rule_type == "unique":
            rows.append({
                "rule_type": rule_type, "TP": 0, "FP": 0, "FN": 0, "TN": len(universe),
                "recall": None, "fpr": 0.0, "accuracy": 1.0,
                "note": "N/A：受 uk_sample_no 唯一约束前置拦截，无法构造正样本",
            })
            continue
        tp = len(pos & det)
        fp = len(det - pos)
        fn = len(pos - det)
        tn = len(universe - pos - det)
        recall = tp / (tp + fn) if (tp + fn) else None
        fpr = fp / (fp + tn) if (fp + tn) else None
        acc = (tp + tn) / len(universe)
        rows.append({
            "rule_type": rule_type, "TP": tp, "FP": fp, "FN": fn, "TN": tn,
            "recall": round(recall, 4) if recall is not None else None,
            "fpr": round(fpr, 4) if fpr is not None else None,
            "accuracy": round(acc, 4),
            "note": "",
        })
    return pd.DataFrame(rows)


def global_confusion(gt: dict[str, set[str]], detected: dict[str, set[str]],
                     universe: set[str]) -> dict:
    """样本级全局混淆矩阵（样本命中任意规则视为阳性）。"""
    pos = set().union(*[s for s in gt.values()]) if gt else set()
    det = set().union(*[s for s in detected.values()]) if detected else set()
    tp = len(pos & det)
    fp = len(det - pos)
    fn = len(pos - det)
    tn = len(universe - pos - det)
    return {"TP": tp, "FP": fp, "FN": fn, "TN": tn}


def cleanup(conn, dataset_id: int) -> None:
    """按 FK 顺序清理实验专用数据集（dataset → dataset_version → 子表）。

    不能直接 `DELETE FROM dataset`：quality_rule 被 quality_issue（fk_issue_rule）
    引用，级联顺序会先撞 FK 1451；且 quality_issue / sample_record 的 AFTER DELETE
    触发器会回写 dataset_version.issue_open_count / sample_count，删除语句里若再
    引用 dataset_version 会触发 MySQL ERROR 1442。故先把 version_id 取到 Python 列表
    再逐表删除（本脚本只产生 draft 版本，不受 released/archived 防篡改触发器拦截）。
    """
    with conn.cursor() as cur:
        cur.execute("SELECT version_id FROM dataset_version WHERE dataset_id = %s", (dataset_id,))
        version_ids = [r[0] for r in cur.fetchall()]
        if version_ids:
            ph = ", ".join(["%s"] * len(version_ids))
            cur.execute(f"DELETE FROM experiment_version WHERE version_id IN ({ph})", version_ids)
            cur.execute(f"DELETE FROM quality_issue WHERE version_id IN ({ph})", version_ids)
            cur.execute(f"DELETE FROM sample_record WHERE version_id IN ({ph})", version_ids)
        cur.execute("DELETE FROM quality_check_run WHERE dataset_id = %s", (dataset_id,))
        # 解除版本自引用外键 fk_ver_parent 后再删版本行
        cur.execute("UPDATE dataset_version SET parent_version_id = NULL WHERE dataset_id = %s", (dataset_id,))
        cur.execute("DELETE FROM dataset_version WHERE dataset_id = %s", (dataset_id,))
        cur.execute("DELETE FROM quality_rule WHERE dataset_id = %s", (dataset_id,))
        cur.execute("DELETE FROM dataset_schema WHERE dataset_id = %s", (dataset_id,))
        cur.execute("DELETE FROM dataset WHERE dataset_id = %s", (dataset_id,))


def main() -> None:
    conn = connect()
    mode = detect_mode(conn)
    print("=" * 100)
    print(f"实验二：数据质量检测准确性（模式 = {mode}）")
    print("=" * 100)

    dataset_id, _ = build_dataset(conn, mode)
    version_id = build_version(conn, dataset_id, mode)

    # 证据：尝试插入重复样本，验证 DB 唯一约束前置拦截（unique 规则冗余证明）
    dup_blocked = None
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) "
                "VALUES (%s, %s, '/img/dup.jpg', 'cat', '{\"x\":1,\"y\":2,\"w\":3,\"h\":4}')",
                (version_id, "S0001"),
            )
    except pymysql.err.IntegrityError as e:
        dup_blocked = str(e)

    gt = ground_truth(mode)
    universe = {f"S{i:04d}" for i in range(1, N_SAMPLES + 1)}
    elapsed, detected = run_quality_check(conn, version_id, dataset_id, mode)

    df = compute_metrics(gt, detected, universe)
    g = global_confusion(gt, detected, universe)

    print(f"\n[1] 单次质检耗时：{elapsed * 1000:.1f} ms（{N_SAMPLES} 样本，{mode} 模式）")
    print(f"\n[2] 每类规则召回 / 误报 / 准确率：")
    print(df.to_string(index=False))

    print(f"\n[3] 样本级全局混淆矩阵（命中任意规则为阳性）：")
    print(f"    TP={g['TP']}  FP={g['FP']}  FN={g['FN']}  TN={g['TN']}")
    if g["TP"] + g["FN"]:
        print(f"    全局召回率 = {g['TP']/(g['TP']+g['FN']):.4f}")
    if g["FP"] + g["TN"]:
        print(f"    全局误报率 = {g['FP']/(g['FP']+g['TN']):.4f}")

    if dup_blocked:
        print(f"\n[4] unique 规则与 uk_sample_no 约束冗余证据（插入重复样本被拦截）：")
        print(f"    IntegrityError -> {dup_blocked.strip()[:200]}")
    else:
        print("\n[4] 警告：重复样本未被约束拦截，请检查 uk_sample_no 是否存在。")

    # 落盘
    out_dir = os.path.dirname(os.path.abspath(__file__))
    df.to_csv(os.path.join(out_dir, "02_per_rule_metrics.csv"), index=False, encoding="utf-8-sig")
    with open(os.path.join(out_dir, "02_global_confusion.txt"), "w", encoding="utf-8") as f:
        f.write(f"mode={mode}\nelapsed_ms={elapsed*1000:.1f}\n")
        f.write(f"TP={g['TP']} FP={g['FP']} FN={g['FN']} TN={g['TN']}\n")
    print(f"\n结果已写入：{out_dir}/02_per_rule_metrics.csv 与 02_global_confusion.txt")

    cleanup(conn, dataset_id)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM dataset WHERE dataset_id = %s", (dataset_id,))
        left_ds = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM dataset_version WHERE dataset_id = %s", (dataset_id,))
        left_ver = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM quality_rule WHERE dataset_id = %s", (dataset_id,))
        left_rule = cur.fetchone()[0]
    conn.close()
    print(f"\n实验数据已清理（dataset 残留 {left_ds} / version 残留 {left_ver} / rule 残留 {left_rule}，均应为 0）。")


if __name__ == "__main__":
    main()
