"""按修复记录与实际实验输入构建复核队列和复跑证据。"""
import json
from fastapi import HTTPException
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_RANK
from app.models.experiment import Experiment, ExperimentConfig, ExperimentVersion
from app.models.sample_record import SampleRecord
from app.models.sys_user import SysUser

# 老实验可能只保留 experiment.version_id，多输入实验以绑定表为准。
INPUTS = """
WITH inputs AS (
    SELECT experiment_id, version_id, purpose FROM experiment_version
    UNION ALL
    SELECT e.experiment_id, e.version_id, 'train'
    FROM experiment e
    WHERE NOT EXISTS (SELECT 1 FROM experiment_version ev WHERE ev.experiment_id=e.experiment_id)
)
"""

QUEUE = INPUTS + """
SELECT e.project_id, p.name AS project_name, e.experiment_id, e.name AS experiment_name,
       e.status AS experiment_status, i.purpose, d.name AS dataset_name,
       q.issue_id, q.sample_no, q.severity, q.detail, rule.rule_name, rule.field_name,
       rr.repair_id, rr.repair_detail, rr.created_at AS repaired_at,
       src.version_id, src.version_no, dst.version_id AS target_id,
       dst.version_no AS target_no, dst.status AS target_status,
       (SELECT MAX(run_id) FROM quality_check_run WHERE version_id = dst.version_id) AS run_id,
       (q.sample_no IS NULL OR EXISTS(
           SELECT 1 FROM sample_record s WHERE s.version_id=dst.version_id AND s.sample_no=q.sample_no
       )) AS target_has_sample,
       EXISTS(SELECT 1 FROM quality_issue x WHERE x.version_id=dst.version_id
              AND x.status='open' AND (x.sample_no <=> q.sample_no)) AS still_open,
       r.review_id, COALESCE(r.revision,0) AS revision, COALESCE(r.status,'pending') AS status,
       r.comparison_id, r.decision, r.due_date, r.assignee_id, u.display_name AS assignee,
       COALESCE(r.due_date<CURRENT_DATE AND r.status<>'closed',0) AS overdue,
       COALESCE(r.updated_at,rr.created_at) AS updated_at,
       CASE WHEN :admin THEN 'owner' ELSE pm.role END AS my_role
FROM repair_record rr
JOIN quality_issue q ON q.issue_id=rr.issue_id AND q.version_id=rr.from_version_id
JOIN quality_rule rule ON rule.rule_id=q.rule_id
JOIN dataset_version src ON src.version_id=rr.from_version_id
JOIN dataset_version dst ON dst.version_id=rr.to_version_id AND dst.dataset_id=src.dataset_id
JOIN dataset d ON d.dataset_id=src.dataset_id
JOIN project p ON p.project_id=d.project_id
JOIN inputs i ON i.version_id=src.version_id
JOIN experiment e ON e.experiment_id=i.experiment_id AND e.project_id=p.project_id
LEFT JOIN experiment_review r ON r.experiment_id=e.experiment_id AND r.repair_id=rr.repair_id
LEFT JOIN sys_user u ON u.user_id=r.assignee_id
LEFT JOIN project_member pm ON pm.project_id=p.project_id AND pm.user_id=:uid
WHERE (:admin OR pm.user_id IS NOT NULL)
"""


def scope(user: SysUser) -> dict:
    return {"uid": user.user_id, "admin": user.role == "admin"}


def review_row(db: Session, user: SysUser, experiment_id: int, repair_id: int) -> dict:
    sql = QUEUE + " AND e.experiment_id=:eid AND rr.repair_id=:rid"
    row = db.execute(text(sql), dict(scope(user), eid=experiment_id, rid=repair_id)).mappings().first()
    if not row:
        raise HTTPException(404, "找不到可访问的实验与修复记录")
    return dict(row)


def input_map(db: Session, experiment_id: int) -> dict[int, str]:
    sql = INPUTS + "SELECT version_id, purpose FROM inputs WHERE experiment_id=:eid ORDER BY version_id"
    return dict(db.execute(text(sql), {"eid": experiment_id}).all())


def replacement_inputs(db: Session, row: dict) -> dict[int, str]:
    bindings = input_map(db, row["experiment_id"])
    if row["target_id"] in bindings:
        return {}
    bindings[row["target_id"]] = bindings.pop(row["version_id"])
    return bindings


def comparisons(db: Session, row: dict) -> list[dict]:
    expected = replacement_inputs(db, row)
    if not expected:
        return []
    candidates = db.execute(text(INPUTS + """
        SELECT e.experiment_id, e.name, e.status, i.version_id, i.purpose
          FROM experiment e JOIN inputs i ON i.experiment_id=e.experiment_id
         WHERE e.project_id=:pid AND e.experiment_id<>:eid
           AND EXISTS (SELECT 1 FROM inputs t WHERE t.experiment_id=e.experiment_id AND t.version_id=:vid)
         ORDER BY e.experiment_id DESC
    """), {"pid": row["project_id"], "eid": row["experiment_id"], "vid": row["target_id"]})
    grouped = {}
    for item in candidates:
        entry = grouped.setdefault(item.experiment_id, {
            "experiment_id": item.experiment_id, "name": item.name, "status": item.status, "bindings": {},
        })
        entry["bindings"][item.version_id] = item.purpose
    return [entry for entry in grouped.values() if entry["bindings"] == expected]


def create_rerun(db: Session, user: SysUser, row: dict) -> int:
    if not row["target_has_sample"]:
        raise HTTPException(409, "修复版本缺少原样本，请核对修复记录")
    if row["target_status"] != "released" or row["still_open"]:
        raise HTTPException(409, "修复版本须已发布，且该样本没有未解决的异常")
    bindings = replacement_inputs(db, row)
    if not bindings:
        raise HTTPException(409, "实验已同时引用修复版本，不能合并两个输入用途")
    source = db.get(Experiment, row["experiment_id"])
    primary = row["target_id"] if source.version_id == row["version_id"] else source.version_id
    versions = db.execute(text("""
        SELECT v.version_id FROM dataset_version v JOIN dataset d ON d.dataset_id=v.dataset_id
        WHERE d.project_id=:pid AND v.status='released' AND v.version_id IN :ids FOR SHARE
    """).bindparams(bindparam("ids", expanding=True)),
        {"pid": source.project_id, "ids": list(bindings)}).scalars().all()
    if set(versions) != set(bindings):
        raise HTTPException(409, "有输入版本当前无法用于复跑，请检查发布状态和所属项目")
    rerun = Experiment(
        name=f"复跑 · {source.name}"[:128], project_id=source.project_id, version_id=primary,
        description=f"复核实验 #{source.experiment_id}，修复记录 #{row['repair_id']}，等待录入实测指标",
        status="running", created_by=user.user_id,
    )
    db.add(rerun)
    db.flush()
    for version_id, purpose in bindings.items():
        db.add(ExperimentVersion(experiment_id=rerun.experiment_id, version_id=version_id, purpose=purpose))
    config = db.get(ExperimentConfig, source.experiment_id)
    if config:
        db.add(ExperimentConfig(
            experiment_id=rerun.experiment_id, random_seed=config.random_seed,
            environment=config.environment, hyperparams=config.hyperparams, code_version=config.code_version,
        ))
    db.flush()
    return rerun.experiment_id


def metric_delta(db: Session, source: int, target: int | None) -> list[dict]:
    if not target:
        return []
    sql = text("""
        SELECT a.metric_name, a.split, a.metric_value AS original, b.metric_value AS revised,
               b.metric_value - a.metric_value AS delta
          FROM experiment_metric a JOIN experiment_metric b
            ON a.metric_name=b.metric_name AND a.split=b.split
         WHERE a.experiment_id=:a AND b.experiment_id=:b ORDER BY a.split, a.metric_name
    """)
    return [dict(r) for r in db.execute(sql, {"a": source, "b": target}).mappings()]


def sample_diff(db: Session, row: dict) -> dict:
    samples = db.query(SampleRecord).filter(
        SampleRecord.version_id.in_([row["version_id"], row["target_id"]]),
        SampleRecord.sample_no == row["sample_no"],
    )
    by_version = {s.version_id: s for s in samples}
    before, after = by_version.get(row["version_id"]), by_version.get(row["target_id"])
    fields = []
    for name in ("label", "is_valid", "numeric_value", "image_path", "bbox_json"):
        old = getattr(before, name, None)
        new = getattr(after, name, None)
        fields.append({"field": name, "before": old, "after": new, "changed": old != new})
    return {"source_present": before is not None, "target_present": after is not None, "fields": fields}


def history(db: Session, review_id: int | None) -> list[dict]:
    if not review_id:
        return []
    rows = db.execute(text("""
        SELECT ev.revision, ev.action, ev.note, ev.created_at, ev.evidence, u.display_name AS operator
          FROM review_event ev JOIN sys_user u ON u.user_id=ev.operator_id
         WHERE ev.review_id=:rid ORDER BY revision DESC
    """), {"rid": review_id}).mappings()
    return [dict(r, evidence=json.loads(r["evidence"])) for r in rows]


def can_manage(row: dict) -> bool:
    return ROLE_RANK.get(row["my_role"], 0) >= ROLE_RANK["reviewer"]


def config_comparison(db: Session, source: int, target: int | None) -> list[dict]:
    """逐项检查影响复现的配置，两个缺失值不代表配置一致。"""
    if target is None:
        return []
    original = db.get(ExperimentConfig, source)
    revised = db.get(ExperimentConfig, target)
    checks = []
    for attr, label in (
        ("code_version", "代码版本"), ("environment", "运行环境"),
        ("random_seed", "随机种子"), ("hyperparams", "超参数"),
    ):
        a = getattr(original, attr, None)
        b = getattr(revised, attr, None)
        if a is None or b is None or a == "" or b == "":
            state = "缺记录"
        elif a == b:
            state = "一致"
        else:
            state = "有变化"
        checks.append({"field": label, "before": a, "after": b, "state": state})
    return checks
