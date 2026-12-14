"""质检异常接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_version_role
from app.models.sys_user import SysUser
from app.models.quality_rule import QualityIssue
from app.schemas.quality import QualityIssueOut
from app.schemas.common import success

router = APIRouter(prefix="/issues", tags=["质检异常"])


@router.get("/version/{version_id}")
def list_issues(
    version_id: int,
    status_filter: str | None = None,
    severity: str | None = None,
    db: Session = Depends(get_db),
    user: SysUser = Depends(get_current_user),
):
    require_version_role(db, user, version_id, "viewer")
    q = db.query(QualityIssue).filter(QualityIssue.version_id == version_id)
    if status_filter:
        q = q.filter(QualityIssue.status == status_filter)
    if severity:
        q = q.filter(QualityIssue.severity == severity)
    issues = q.order_by(QualityIssue.severity.desc(), QualityIssue.detected_at.desc()).all()
    return success(data=[QualityIssueOut.model_validate(i).model_dump() for i in issues])


@router.get("/{issue_id}")
def get_issue(issue_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    i = db.query(QualityIssue).filter(QualityIssue.issue_id == issue_id).first()
    if not i:
        raise HTTPException(status_code=404, detail="异常不存在")
    require_version_role(db, user, i.version_id, "viewer")
    return success(data=QualityIssueOut.model_validate(i).model_dump())


@router.post("/{issue_id}/waive")
def waive_issue(issue_id: int, reason: str, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    i = db.query(QualityIssue).filter(QualityIssue.issue_id == issue_id).first()
    if not i:
        raise HTTPException(status_code=404, detail="异常不存在")
    if i.status != "open":
        raise HTTPException(status_code=409, detail=f"异常状态为{i.status}，无法豁免")
    # 豁免意味着放行质量风险，需要 reviewer 及以上
    require_version_role(db, user, i.version_id, "reviewer")
    i.status = "waived"
    i.detail = f"{i.detail} | 豁免原因: {reason}" if i.detail else f"豁免原因: {reason}"
    db.commit()
    return success(data=QualityIssueOut.model_validate(i).model_dump())
