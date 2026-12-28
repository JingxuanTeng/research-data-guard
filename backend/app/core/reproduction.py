"""实验归档：带完整输入快照、复核事件和校验清单的 ZIP。"""
import csv
import hashlib
from html import escape
import io
import json
import tempfile
from datetime import datetime, timezone
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import reviews
from app.models.sample_record import SampleRecord


def write_samples(db: Session, version_id: int, output) -> int:
    writer = csv.writer(output)
    writer.writerow(["sample_no", "image_path", "label", "bbox_json", "numeric_value", "is_valid"])
    rows = (db.query(SampleRecord)
            .filter(SampleRecord.version_id == version_id)
            .order_by(SampleRecord.sample_id).yield_per(500))
    count = 0
    for sample in rows:
        writer.writerow([
            sample.sample_no, sample.image_path or "", sample.label or "",
            json.dumps(sample.bbox_json, ensure_ascii=False) if sample.bbox_json is not None else "",
            sample.numeric_value, sample.is_valid,
        ])
        count += 1
    return count


def json_bytes(value) -> bytes:
    return json.dumps(jsonable_encoder(value), ensure_ascii=False, indent=2).encode("utf-8")


def write_inputs(db: Session, archive: ZipFile, experiment: dict) -> list[dict]:
    inputs = []
    for version_id, purpose in reviews.input_map(db, experiment["experiment_id"]).items():
        row = db.execute(text("""
            SELECT v.version_id, v.version_no, v.status, v.dataset_id, d.name AS dataset,
                   q.run_id, q.run_at, q.score, q.issue_count
            FROM dataset_version v JOIN dataset d ON v.dataset_id=d.dataset_id
            LEFT JOIN quality_check_run q ON q.run_id=(
                SELECT MAX(run_id) FROM quality_check_run WHERE version_id=v.version_id
            )
            WHERE v.version_id=:vid AND d.project_id=:pid
        """), {"vid": version_id, "pid": experiment["project_id"]}).mappings().first()
        if not row:
            raise HTTPException(409, "实验输入缺失或项目不一致，已取消导出")
        filename = f"inputs/{version_id}-{purpose}.csv"
        with archive.open(filename, "w", force_zip64=True) as stream:
            with io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as output:
                count = write_samples(db, version_id, output)
        inputs.append(dict(row, purpose=purpose, file=filename, sample_count=count))
    return inputs


def build_package(db: Session, experiment: dict):
    eid = experiment["experiment_id"]
    metrics = db.execute(text("""
        SELECT metric_name, split, metric_value FROM experiment_metric
        WHERE experiment_id=:eid ORDER BY split, metric_name
    """), {"eid": eid}).mappings().all()
    tasks = db.execute(text("""
        SELECT r.review_id, r.experiment_id, r.comparison_id, r.repair_id, r.status, r.decision,
               q.sample_no, rr.from_version_id, rr.to_version_id, rr.repair_detail
        FROM experiment_review r JOIN repair_record rr ON rr.repair_id=r.repair_id
        JOIN quality_issue q ON q.issue_id=rr.issue_id
        WHERE r.experiment_id=:eid OR r.comparison_id=:eid ORDER BY r.review_id
    """), {"eid": eid}).mappings().all()
    records = [dict(t, events=reviews.history(db, t["review_id"])) for t in tasks]
    config = experiment.get("config") or {}
    missing = [key for key in ("code_version", "environment", "random_seed", "hyperparams")
               if config.get(key) is None or config.get(key) == ""]
    output = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
    try:
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            inputs = write_inputs(db, archive, experiment)
            manifest = {
                "schema": 1, "exported_at": datetime.now(timezone.utc),
                "experiment": experiment, "missing_config": missing,
                "inputs": inputs, "metric_count": len(metrics), "review_count": len(records),
            }
            archive.writestr("report.html", report_html(manifest, metrics, records))
            archive.writestr("manifest.json", json_bytes(manifest))
            archive.writestr("metrics.json", json_bytes([dict(m) for m in metrics]))
            archive.writestr("reviews.json", json_bytes(records))
            archive.writestr("README.txt", (
                f"研数盾 · 实验 #{eid} 数据复现包\n"
                "manifest.json 记录实验参数、输入用途、导出时间及导出时最近一次质检。\n"
                "inputs/ 为按样本 ID 排序的 CSV 快照，图像列仅保存原路径。\n"
                "metrics.json 保存实测指标。reviews.json 保存关联复核及其历史记录。\n"
                "请另备训练代码、图像文件和运行环境。\n"
                f"缺失配置：{', '.join(missing) or '无'}\n"
                "在解压目录中可执行 sha256sum -c SHA256SUMS 核对各文件。\n"
            ).encode("utf-8"))
            checksums = []
            for name in archive.namelist():
                digest = hashlib.sha256()
                with archive.open(name) as stream:
                    for chunk in iter(lambda: stream.read(128 * 1024), b""):
                        digest.update(chunk)
                checksums.append(f"{digest.hexdigest()}  {name}\n")
            archive.writestr("SHA256SUMS", "".join(checksums))
        output.seek(0)
        return output
    except Exception:
        output.close()
        raise


def report_html(manifest, metrics, records) -> bytes:
    """在离线环境查看和打印复现包的关键证据。"""
    def display(value):
        if value is None:
            return "缺记录"
        if isinstance(value, (list, dict)):
            value = json.dumps(value, ensure_ascii=False, sort_keys=True)
        return escape(str(value))

    def table(labels, rows):
        heads = "".join(f"<th>{display(label)}</th>" for label in labels)
        body = []
        for row in rows:
            cells = "".join(f"<td>{display(value)}</td>" for value in row)
            body.append(f"<tr>{cells}</tr>")
        if not body:
            return "<p>暂无记录</p>"
        return f"<table><thead><tr>{heads}</tr></thead><tbody>{''.join(body)}</tbody></table>"

    exp = manifest["experiment"]
    config = exp["config"] or {}
    parts = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>研数盾 · 实验复现报告</title>
    <style>
    body{font:15px/1.65 system-ui,sans-serif;max-width:980px;margin:40px auto;
         padding:0 20px;color:#173936;overflow-wrap:anywhere}
    header{border-top:5px solid #12816b;padding-top:18px}
    small,p{color:#526962}h1,h2,h3{line-height:1.4;break-after:avoid}
    h2{margin:30px 0 10px;font-size:19px}
    table{border-collapse:collapse;width:100%;font-size:14px}
    th,td{padding:9px 12px;border-bottom:1px solid #d6e6e1;text-align:left}
    th{background:#edf7f4}tr{break-inside:avoid}
    @media print{body{margin:0;padding:0}@page{margin:16mm}}
    </style><body><header>研数盾　/　实验复现报告""",
        f"<h1>#{exp['experiment_id']}　{display(exp['name'])}</h1>",
        f"<small>生成于 {display(manifest['exported_at'].isoformat())} · 实验状态 {display(exp['status'])}</small></header>",
        "<h2>数据快照</h2>",
        table(["数据集", "版本", "输入用途", "样本数", "最近质检批次", "评分"], (
            (r["dataset"], r["version_no"], r["purpose"], r["sample_count"], r["run_id"], r["score"])
            for r in manifest["inputs"])),
        "<p>质检与复核信息以导出时间为准。样本文件保存原始图像路径。</p>",
        "<h2>复现条件</h2>",
        table(["配置项", "记录值"], [
            ("代码版本", config.get("code_version")), ("运行环境", config.get("environment")),
            ("随机种子", config.get("random_seed")), ("超参数", config.get("hyperparams")),
        ]),
        "<h2>实验指标</h2>",
        table(["划分", "指标", "实测值"], ((m["split"], m["metric_name"], m["metric_value"]) for m in metrics)),
        f"<h2>相关复核 · {len(records)} 项</h2>",
    ]
    for task in records:
        parts.append(f"<h3>任务 #{task['review_id']} · 样本 {display(task['sample_no'])}</h3>")
        parts.append(f"<p>原实验 #{task['experiment_id']} · 对照实验 {display(task['comparison_id'])}"
                     f" · 处理状态 {display(task['status'])} · {display(task['repair_detail'])}</p>")
        parts.append(table(["时间", "操作人", "操作", "处理依据"], (
            (event["created_at"], event["operator"], event["action"], event["note"])
            for event in reversed(task["events"]))))
        for event in task["events"]:
            if event["action"] != "close":
                continue
            evidence = event["evidence"]
            parts.append(f"<h3>第 {event['revision']} 次变更 · {display(evidence['decision'])}</h3>")
            parts.append(table(["条件", "核对结果"], (
                (c["field"], c["state"]) for c in evidence.get("config_checks", []))))
            parts.append(table(["划分", "指标", "原值", "对照值", "差值"], (
                (m["split"], m["metric_name"], m["original"], m["revised"], m["delta"])
                for m in evidence["metrics"])))
    parts.append("</body></html>")
    return "".join(parts).encode("utf-8")
