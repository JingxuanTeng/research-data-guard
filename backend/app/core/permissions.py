"""项目级 RBAC 校验。

角色等级：viewer(1) < reviewer(2) < editor(3) < owner(4)
系统管理员（sys_user.role='admin'）直接放行。
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.project import Project, ProjectMember
from app.models.sys_user import SysUser
from app.models.dataset import Dataset
from app.models.dataset_version import DatasetVersion

ROLE_RANK = {"viewer": 1, "reviewer": 2, "editor": 3, "owner": 4}

# 项目内动作 → 所需最低角色（系统 admin 全放行，不参与矩阵）。
# 与各 Router 中 require_* 的 min_role 严格一致，作为前端权限矩阵页的单一数据来源。
PERMISSION_MATRIX: dict[str, str] = {
    "浏览": "viewer",
    "上传": "editor",
    "建版本": "editor",
    "质检": "editor",
    "修复": "editor",
    "发布": "reviewer",
    "豁免": "reviewer",
    "归档": "owner",
    "分派复核": "reviewer",
    "登记复跑": "editor",
    "成员管理": "owner",
}


def _require(project_id: int | None, user: SysUser, db: Session, min_role: str) -> None:
    if user.role == "admin":
        return
    if project_id is None:
        raise HTTPException(status_code=404, detail="所属项目不存在")

    member = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user.user_id
    ).first()
    if not member:
        raise HTTPException(status_code=403, detail="你不是该项目成员，无权操作")
    if ROLE_RANK.get(member.role, 0) < ROLE_RANK[min_role]:
        raise HTTPException(
            status_code=403,
            detail=f"权限不足：需要 {min_role} 及以上，当前为 {member.role}",
        )


def dataset_project_id(db: Session, dataset_id: int) -> int | None:
    row = db.query(Dataset.project_id).filter(Dataset.dataset_id == dataset_id).first()
    return row[0] if row else None


def version_project_id(db: Session, version_id: int) -> int | None:
    row = (
        db.query(Dataset.project_id)
        .join(DatasetVersion, DatasetVersion.dataset_id == Dataset.dataset_id)
        .filter(DatasetVersion.version_id == version_id)
        .first()
    )
    return row[0] if row else None


def require_project_role(db: Session, user: SysUser, project_id: int | None, min_role: str) -> None:
    """按项目 ID 校验角色。"""
    _require(project_id, user, db, min_role)


def require_dataset_role(db: Session, user: SysUser, dataset_id: int, min_role: str) -> None:
    _require(dataset_project_id(db, dataset_id), user, db, min_role)


def require_version_role(db: Session, user: SysUser, version_id: int, min_role: str) -> None:
    _require(version_project_id(db, version_id), user, db, min_role)


def require_owner(db: Session, user: SysUser, project_id: int) -> None:
    """项目内 owner 才可管理的操作（成员增删）。"""
    if user.role == "admin":
        return
    p = db.query(Project).filter(Project.project_id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    if p.owner_id == user.user_id:
        return
    _require(project_id, user, db, "owner")


def allowed_project_ids(db: Session, user: SysUser) -> set[int] | None:
    """返回用户有权浏览的项目 ID 集合；系统管理员返回 None（全库可见）。"""
    if user.role == "admin":
        return None
    rows = db.query(ProjectMember.project_id).filter(ProjectMember.user_id == user.user_id).all()
    return {int(r[0]) for r in rows}


def allowed_dataset_ids(db: Session, user: SysUser) -> set[int] | None:
    """返回用户有权浏览的数据集 ID 集合；系统管理员返回 None（全库可见）。"""
    pids = allowed_project_ids(db, user)
    if pids is None:
        return None
    if not pids:
        return set()
    rows = db.query(Dataset.dataset_id).filter(Dataset.project_id.in_(pids)).all()
    return {int(r[0]) for r in rows}
