"""审计日志接口"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.audit_log import AuditLog
from app.schemas.experiment import AuditLogOut
from app.schemas.common import success

router = APIRouter(prefix="/audit", tags=["审计"])


@router.get("")
def list_audit_logs(
    entity_type: str | None = None,
    entity_id: int | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    q = db.query(AuditLog)
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type)
    if entity_id:
        q = q.filter(AuditLog.entity_id == entity_id)
    logs = q.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return success(data=[AuditLogOut.model_validate(l).model_dump() for l in logs])
