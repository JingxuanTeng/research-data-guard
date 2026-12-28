"""数据库实验中心接口（查看 / 视图 / 索引 / 完整性 / 过程与触发器 / 创新点 / 复位）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core import lab_cities, lab_service
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models.sys_user import SysUser
from app.schemas.common import success
from app.schemas.lab import (
    ConcurrencyRequest,
    IntegrityRunRequest, ParentTrial, ChildTrial,
    RoutineRunRequest,
    TriggerDemoRequest,
    ViewResetRequest,
    ViewUpdateRequest,
)

router = APIRouter(prefix="/lab", tags=["实验中心"])


# ---------------- 总览 / 元数据 ----------------
@router.get("/overview")
def lab_overview(user: SysUser = Depends(get_current_user)):
    """基线守恒 6 项 + 对象计数 + 能力降级标志（登录可读）。"""
    return success(data=lab_service.get_overview(user))


@router.get("/catalog")
def lab_catalog(
    tab: str | None = Query(default=None, pattern="^[a-h]$"),
    user: SysUser = Depends(get_current_user),
):
    """SQL 原文与预期（后端常量，不接受前端 SQL）。"""
    return success(data=lab_service.get_catalog(tab))


# ---------------- Tab a 视图实验 ----------------
@router.get("/views")
def lab_views(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.list_views())


@router.get("/views/{name}/rows")
def lab_view_rows(
    name: str,
    limit: int = Query(default=50, ge=1, le=200),
    user: SysUser = Depends(get_current_user),
):
    return success(data=lab_service.view_rows(name, limit))


@router.get("/views/{name}/definition")
def lab_view_definition(name: str, user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.view_definition(name))


@router.post("/views/ensure")
def lab_view_ensure(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    res = lab_service.ensure_view()
    lab_service.audit_safe(db, user.user_id, "lab", 0, "lab_view_ensure", {
        "view": res["view"], "ms": res["duration_ms"],
    })
    return success(data=res)


@router.post("/views/demo/query")
def lab_view_demo_query(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.demo_query_view())


@router.post("/views/demo/update")
def lab_view_demo_update(
    req: ViewUpdateRequest,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    res = lab_service.demo_update_view(req.id, req.description, db, user.user_id)
    return success(data=res)


@router.post("/views/demo/preview")
def lab_view_preview(req: ViewUpdateRequest, user: SysUser = Depends(require_admin)):
    """在独立事务中验证视图写入，读取对照行后回滚。"""
    return success(data=lab_service.demo_update_view(req.id, req.description, None, user.user_id, preview=True))


@router.post("/views/demo/reset")
def lab_view_demo_reset(
    req: ViewResetRequest | None = None,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row_id = req.id if req is not None else None
    return success(data=lab_service.demo_reset_view(row_id, db, user.user_id))


# ---------------- Tab b 索引实验 ----------------
@router.get("/indexes")
def lab_indexes(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.list_indexes())


@router.get("/indexes/hash")
def lab_hash_evidence(
    city_id: int = Query(default=lab_cities.DEFAULT_CITY, gt=0),
    user: SysUser = Depends(get_current_user),
):
    return success(data=lab_service.hash_evidence(city_id))


@router.post("/indexes/hash/reseed")
def lab_hash_reseed(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    return success(data=lab_service.reseed_hash(db, user.user_id))


# ---------------- Tab c 完整性实验 ----------------
@router.get("/integrity/tables")
def lab_integrity_tables(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.integrity_tables())


@router.post("/integrity/trial")
def lab_integrity_trial(
    req: ParentTrial | ChildTrial,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return success(data=lab_service.integrity_trial(req, db, user.user_id))


@router.post("/integrity/run")
def lab_integrity_run(
    req: IntegrityRunRequest,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return success(data=lab_service.run_integrity(req.case_id, db, user.user_id))


# ---------------- Tab d 过程与触发器实验 ----------------
@router.get("/routines")
def lab_routines(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.list_routines())


@router.get("/triggers")
def lab_triggers(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.list_triggers())


@router.get("/triggers/{name}")
def lab_trigger_detail(name: str, user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.trigger_detail(name))


@router.post("/routines/run")
def lab_routine_run(
    req: RoutineRunRequest,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return success(data=lab_service.run_routine(req.name, req.args, db, user.user_id))


@router.post("/triggers/demo")
def lab_trigger_demo(
    req: TriggerDemoRequest = TriggerDemoRequest(),
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return success(data=lab_service.run_trigger_demo(req.version_id, db, user.user_id))


# ---------------- Tab g 并发控制实验 ----------------
@router.post("/concurrency/run")
def lab_concurrency_run(
    req: ConcurrencyRequest,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return success(data=lab_service.run_concurrency(req.scenario, db, user.user_id))


# ---------------- Tab h 创新点 ----------------
@router.get("/innovations")
def lab_innovations(user: SysUser = Depends(get_current_user)):
    return success(data=lab_service.get_innovations())


# ---------------- 演示复位（N4） ----------------
@router.post("/reset-demo")
def lab_reset_demo(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    return success(data=lab_service.reset_demo(db, user.user_id))
