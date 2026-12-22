"""数据库实验中心：备份 / 恢复 / 调度接口（Tab e，执行类全部 admin）。"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core import lab_service
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models.sys_user import SysUser
from app.schemas.common import success
from app.schemas.lab import RestoreRequest, ScheduleUpdateRequest

router = APIRouter(prefix="/lab", tags=["实验中心-备份恢复"])


@router.post("/backup")
def lab_backup_create(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    """立即备份（mysqldump，单飞锁防双击）。"""
    return success(data=lab_service.create_backup(db, user.user_id))


@router.get("/backups")
def lab_backups(
    limit: int = Query(default=50, ge=1, le=200),
    user: SysUser = Depends(require_admin),
):
    """备份台账（admin：备份文件名与下载属敏感面）。"""
    return success(data=lab_service.list_backups(limit))


@router.post("/backups/prune")
def lab_backups_prune(user: SysUser = Depends(require_admin), db: Session = Depends(get_db)):
    """按 keep_n 清理旧备份文件（保留 backup_record 台账行；pre_restore 不参与）。"""
    return success(data=lab_service.prune_backups(db, user.user_id))


@router.get("/backups/{backup_id}/download")
def lab_backup_download(backup_id: int, user: SysUser = Depends(require_admin)):
    target, file_name = lab_service.backup_download_path(backup_id)
    return FileResponse(
        path=str(target),
        media_type="application/octet-stream",
        filename=file_name,
    )


@router.post("/backups/{backup_id}/restore")
def lab_backup_restore(
    backup_id: int,
    req: RestoreRequest | None = None,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """整库恢复：必须手输 RESTORE（后端二次校验），自动 pre_restore 快照后导入。"""
    confirm = req.confirm if req is not None else ""
    return success(data=lab_service.restore_backup(db, backup_id, confirm, user.user_id))


@router.get("/backup-schedule")
def lab_backup_schedule_get(user: SysUser = Depends(get_current_user)):
    """定时备份配置（只读，登录可读）。"""
    return success(data=lab_service.get_schedule())


@router.put("/backup-schedule")
def lab_backup_schedule_put(
    req: ScheduleUpdateRequest,
    user: SysUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return success(data=lab_service.update_schedule(req, db, user.user_id))
