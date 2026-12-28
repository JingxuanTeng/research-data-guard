"""修复接口"""
import json
import re
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, text
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_version_role
from app.models.sys_user import SysUser
from app.models.dataset_version import DatasetVersion
from app.models.sample_record import SampleRecord, SampleRecordHist
from app.models.quality_rule import QualityIssue
from app.models.repair_record import RepairRecord
from app.models.audit_log import AuditLog
from app.api.v1.imports import _signal_message
from app.schemas.version import RepairRequest, BatchRepairRequest, VersionOut
from app.schemas.quality import QualityIssueOut
from app.schemas.common import success

router = APIRouter(prefix="/repairs", tags=["数据修复"])


def _run_recheck(db: Session, version_id: int, dataset_id: int) -> dict:
    """应用层编排的自动复检：修复提交后调用 sp_run_quality_check(...,'auto') 并回读。"""
    try:
        result = db.execute(
            text("CALL sp_run_quality_check(:v, :d, 'auto')"),
            {"v": version_id, "d": dataset_id},
        )
        row = result.mappings().first()
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=_signal_message(e, "自动复检失败"))

    open_issues = db.query(QualityIssue).filter(
        QualityIssue.version_id == version_id, QualityIssue.status == "open"
    ).order_by(QualityIssue.issue_id).all()
    return {
        "score": float(row["score"]) if row and row["score"] is not None else None,
        "run_id": row["run_id"] if row else None,
        "open_issues": [QualityIssueOut.model_validate(i).model_dump() for i in open_issues],
    }


def _repair_value(field: str, value: str):
    if field == "numeric_value":
        if not re.fullmatch(r"[+-]?(?:[0-9]{1,8}(?:\.[0-9]{1,4})?|\.[0-9]{1,4})", value.strip()):
            raise HTTPException(status_code=422, detail="数值最多支持 8 位整数和 4 位小数")
        return Decimal(value.strip())
    if field not in ("sample_no", "image_path", "label", "bbox_json"):
        raise HTTPException(status_code=422, detail="不支持修复该字段")
    if not value.strip():
        raise HTTPException(status_code=422, detail="修复值不能为空")
    if field != "bbox_json":
        return value
    try:
        parsed = json.loads(value)
    except ValueError:
        parsed = None
    if not isinstance(parsed, (dict, list)):
        raise HTTPException(status_code=422, detail="标注框必须是 JSON 对象或数组")
    return parsed


def _clone_version_samples(db: Session, from_version_id: int, to_version_id: int) -> None:
    """集合式复制源版本全量样本到新版本（单条 INSERT ... SELECT，避免逐行 ORM flush 往返）。"""
    db.execute(
        text(
            "INSERT INTO sample_record "
            "(version_id, sample_no, image_path, label, bbox_json, numeric_value, is_valid) "
            "SELECT :to_vid, sample_no, image_path, label, bbox_json, numeric_value, is_valid "
            "FROM sample_record WHERE version_id = :from_vid"
        ),
        {"to_vid": to_version_id, "from_vid": from_version_id},
    )


@router.post("")
def repair_and_create_version(req: RepairRequest, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """修复异常并生成新版本（全量快照 + 变更）"""
    issue = db.query(QualityIssue).filter(QualityIssue.issue_id == req.issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="异常不存在")
    if issue.status != "open":
        raise HTTPException(status_code=409, detail=f"异常状态为{issue.status}，无法修复")
    # 修改数据内容需要 editor 及以上
    require_version_role(db, user, issue.version_id, "editor")

    from_version = db.query(DatasetVersion).filter(DatasetVersion.version_id == issue.version_id).first()

    if issue.sample_no != req.sample_no:
        raise HTTPException(status_code=422, detail="样本编号与异常记录不一致")
    new_val = _repair_value(req.field_name, req.new_value)
    if db.query(DatasetVersion).filter_by(dataset_id=from_version.dataset_id,
                                          version_no=req.new_version_no).first():
        raise HTTPException(status_code=409, detail="版本号已存在，请选择其他版本号")

    try:
        # 创建新版本（全量快照）
        new_version = DatasetVersion(
            dataset_id=from_version.dataset_id,
            version_no=req.new_version_no,
            parent_version_id=from_version.version_id,
            status="draft",
            sample_count=0,
            issue_open_count=0,
            created_by=user.user_id,
        )
        db.add(new_version)
        db.flush()

        # 集合式复制全量样本，并按索引仅回查待修复的目标样本
        _clone_version_samples(db, from_version.version_id, new_version.version_id)
        target = db.query(SampleRecord).filter(
            SampleRecord.version_id == new_version.version_id,
            SampleRecord.sample_no == req.sample_no,
        ).first()
        if not target:
            raise HTTPException(status_code=404, detail=f"样本{req.sample_no}不存在")

        old_val = getattr(target, req.field_name, None)
        if req.field_name == "bbox_json" and old_val is not None:
            old_val = json.dumps(old_val)
        setattr(target, req.field_name, new_val)
        target.is_valid = 1

        # 记录变更历史
        hist = SampleRecordHist(
            sample_id=target.sample_id,
            version_id=new_version.version_id,
            field_name=req.field_name,
            old_value=str(old_val) if old_val is not None else None,
            new_value=str(new_val) if new_val is not None else None,
        )
        db.add(hist)
        db.flush()

        # 创建修复记录（触发器会回写issue状态）
        repair = RepairRecord(
            from_version_id=from_version.version_id,
            to_version_id=new_version.version_id,
            issue_id=issue.issue_id,
            operator_id=user.user_id,
            repair_detail=req.repair_detail,
        )
        db.add(repair)

        # 审计
        audit = AuditLog(
            operator_id=user.user_id, entity_type="version",
            entity_id=new_version.version_id, action="repair_create",
            detail=f"修复异常#{issue.issue_id}，创建新版本{req.new_version_no}",
        )
        db.add(audit)
        new_version_id = new_version.version_id
        dataset_id = from_version.dataset_id
        repaired_sample_no = req.sample_no
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(new_version)

    # 自动复检（应用层编排，不在触发器内触发质检，避免改同表报错）
    recheck = _run_recheck(db, new_version_id, dataset_id)
    resolved = not any(o["sample_no"] == repaired_sample_no for o in recheck["open_issues"])
    recheck["resolved"] = resolved
    if not resolved:
        recheck["message"] = "修复未完全解决：该样本仍存在 open 异常"

    return success(data={
        "new_version": VersionOut.model_validate(new_version).model_dump(),
        "repair_id": repair.repair_id,
        "hist_id": hist.hist_id,
        "recheck": recheck,
    })


@router.post("/batch")
def batch_repair(req: BatchRepairRequest, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """批量修复：一次生成一个新版本，同时修复多条 open 异常（单事务）。

    - 所有异常必须属于同一个源版本且状态为 open
    - 版本号冲突 / 样本不存在 时整批回滚，不会产生半成品版本
    """
    if not req.items:
        raise HTTPException(status_code=422, detail="至少选择一条要修复的异常")

    issues = db.query(QualityIssue).filter(
        QualityIssue.issue_id.in_([i.issue_id for i in req.items])
    ).all()
    issue_map = {i.issue_id: i for i in issues}

    missing = [i.issue_id for i in req.items if i.issue_id not in issue_map]
    if missing:
        raise HTTPException(status_code=404, detail=f"异常不存在: {missing}")

    not_open = [i.issue_id for i in req.items if issue_map[i.issue_id].status != "open"]
    if not_open:
        raise HTTPException(status_code=409, detail=f"以下异常不是 open 状态，无法修复: {not_open}")

    from_version_ids = {issue_map[i.issue_id].version_id for i in req.items}
    if len(from_version_ids) > 1:
        raise HTTPException(status_code=422, detail="批量修复的异常必须来自同一个版本")
    from_version_id = from_version_ids.pop()

    require_version_role(db, user, from_version_id, "editor")

    from_version = db.query(DatasetVersion).filter(DatasetVersion.version_id == from_version_id).first()
    exists = db.query(DatasetVersion).filter(
        DatasetVersion.dataset_id == from_version.dataset_id,
        DatasetVersion.version_no == req.new_version_no).first()
    if exists:
        raise HTTPException(status_code=409, detail=f"版本号{req.new_version_no}已存在")

    try:
        new_version = DatasetVersion(
            dataset_id=from_version.dataset_id,
            version_no=req.new_version_no,
            parent_version_id=from_version.version_id,
            status="draft",
            sample_count=0,
            issue_open_count=0,
            created_by=user.user_id,
        )
        db.add(new_version)
        db.flush()

        _clone_version_samples(db, from_version_id, new_version.version_id)
        target_sample_nos = list({
            issue_map[item.issue_id].sample_no
            for item in req.items
            if issue_map[item.issue_id].sample_no
        })
        target_rows = (
            db.query(SampleRecord).filter(
                SampleRecord.version_id == new_version.version_id,
                SampleRecord.sample_no.in_(target_sample_nos),
            ).all()
            if target_sample_nos
            else []
        )
        new_sample_map = {s.sample_no: s for s in target_rows}

        repaired = []
        for item in req.items:
            issue = issue_map[item.issue_id]
            target = new_sample_map.get(issue.sample_no)
            if not target:
                raise HTTPException(
                    status_code=404,
                    detail=f"异常#{item.issue_id}对应样本{issue.sample_no}在当前版本中不存在")
            new_val = _repair_value(item.field_name, item.new_value)
            old_val = getattr(target, item.field_name)
            if item.field_name == "bbox_json" and old_val is not None:
                old_val = json.dumps(old_val)
            setattr(target, item.field_name, new_val)
            target.is_valid = 1

            db.add(SampleRecordHist(
                sample_id=target.sample_id, version_id=new_version.version_id,
                field_name=item.field_name,
                old_value=str(old_val) if old_val is not None else None,
                new_value=str(new_val) if new_val is not None else None,
            ))
            repair = RepairRecord(
                from_version_id=from_version_id, to_version_id=new_version.version_id,
                issue_id=issue.issue_id, operator_id=user.user_id,
                repair_detail=req.repair_detail,
            )
            db.add(repair)
            db.flush()
            repaired.append({"issue_id": issue.issue_id, "repair_id": repair.repair_id})

        db.add(AuditLog(
            operator_id=user.user_id, entity_type="version",
            entity_id=new_version.version_id, action="repair_batch",
            detail=f"批量修复 {len(repaired)} 条异常，创建新版本{req.new_version_no}",
        ))
        new_version_id = new_version.version_id
        dataset_id = from_version.dataset_id
        repaired_sample_nos = {issue_map[i.issue_id].sample_no for i in req.items}
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(new_version)

    # 自动复检（应用层编排）
    recheck = _run_recheck(db, new_version_id, dataset_id)
    resolved = all(
        not any(o["sample_no"] == sn for o in recheck["open_issues"])
        for sn in repaired_sample_nos
    )
    recheck["resolved"] = resolved
    if not resolved:
        recheck["message"] = "修复未完全解决：仍有样本存在 open 异常"

    return success(data={
        "new_version": VersionOut.model_validate(new_version).model_dump(),
        "repaired_count": len(repaired),
        "items": repaired,
        "recheck": recheck,
    })


@router.get("/version/{version_id}")
def list_repairs_by_version(
    version_id: int,
    direction: Literal["from", "to", "all"] = Query(
        "from",
        description="查询方向：from=该版本作为修复源（默认，兼容旧调用）；to=该版本为修复产出的新版本；all=两个方向都返回",
    ),
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    """按版本查询修复记录，支持 from / to / all 三种方向。"""
    query = db.query(RepairRecord)
    if direction == "from":
        query = query.filter(RepairRecord.from_version_id == version_id)
    elif direction == "to":
        query = query.filter(RepairRecord.to_version_id == version_id)
    else:  # all：该版本参与过的全部修复（作为源或被修复出的目标）
        query = query.filter(or_(
            RepairRecord.from_version_id == version_id,
            RepairRecord.to_version_id == version_id,
        ))
    repairs = query.order_by(RepairRecord.repair_id).all()
    return success(data=[{
        "repair_id": r.repair_id,
        "from_version_id": r.from_version_id,
        "to_version_id": r.to_version_id,
        "issue_id": r.issue_id,
        "operator_id": r.operator_id,
        "repair_detail": r.repair_detail,
        "created_at": str(r.created_at),
    } for r in repairs])


@router.get("/version/{version_id}/before-after")
def repair_before_after(version_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """修复前后对比：脱敏视图 v_repair_overview + 行级变更历史 sample_record_hist。"""
    rows = db.execute(text("""
        SELECT vo.repair_id, vo.sample_no, h.field_name, h.old_value, h.new_value,
               vo.issue_status, vo.from_version_no, vo.to_version_no, vo.operator_name, vo.created_at
          FROM v_repair_overview vo
          JOIN sample_record_hist h ON h.repair_id = vo.repair_id
         WHERE vo.from_version_id = :vid OR vo.to_version_id = :vid
         ORDER BY vo.repair_id, h.hist_id
    """), {"vid": version_id}).mappings().all()
    return success(data=[dict(r) for r in rows])
