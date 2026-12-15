"""项目接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_owner, PERMISSION_MATRIX, ROLE_RANK
from app.models.sys_user import SysUser
from app.models.project import Project, ProjectMember
from app.schemas.project import ProjectCreate, ProjectOut, MemberAdd, MemberRoleUpdate, MemberOut
from app.schemas.common import success

router = APIRouter(prefix="/projects", tags=["项目"])


@router.get("")
def list_projects(db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    projects = db.query(Project).join(ProjectMember, ProjectMember.project_id == Project.project_id) \
        .filter(ProjectMember.user_id == user.user_id).all()
    return success(data=[ProjectOut.model_validate(p).model_dump() for p in projects])


@router.get("/permissions-matrix")
def permissions_matrix(user: SysUser = Depends(get_current_user)):
    """返回「动作 × 项目内角色」的允许/拒绝矩阵（admin 全放行，不在矩阵内）。"""
    roles = ["viewer", "reviewer", "editor", "owner"]
    matrix = {
        action: {role: ROLE_RANK[role] >= ROLE_RANK[min_role] for role in roles}
        for action, min_role in PERMISSION_MATRIX.items()
    }
    return success(data={
        "roles": roles,
        "actions": list(PERMISSION_MATRIX.keys()),
        "matrix": matrix,
    })


@router.post("")
def create_project(req: ProjectCreate, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    p = Project(name=req.name, description=req.description, owner_id=user.user_id)
    db.add(p)
    db.flush()
    m = ProjectMember(project_id=p.project_id, user_id=user.user_id, role="owner")
    db.add(m)
    db.commit()
    return success(data=ProjectOut.model_validate(p).model_dump())


@router.get("/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    p = db.query(Project).filter(Project.project_id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    member = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user.user_id).first()
    if not member:
        raise HTTPException(status_code=403, detail="无权访问此项目")
    return success(data=ProjectOut.model_validate(p).model_dump())


ALLOWED_MEMBER_ROLES = {"owner", "editor", "reviewer", "viewer"}


@router.post("/{project_id}/members")
def add_member(project_id: int, req: MemberAdd, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    # 参数与存在性校验：避免 FK/PK 冲突直接抛 IntegrityError 变成 500
    if req.role not in ALLOWED_MEMBER_ROLES:
        raise HTTPException(status_code=422, detail=f"角色非法，可选值: {sorted(ALLOWED_MEMBER_ROLES)}")
    p = db.query(Project).filter(Project.project_id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    # 成员管理属于项目所有者权限
    require_owner(db, user, project_id)
    target = db.query(SysUser).filter(SysUser.user_id == req.user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")
    exists = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id, ProjectMember.user_id == req.user_id).first()
    if exists:
        raise HTTPException(status_code=409, detail=f"用户{req.user_id}已是该项目成员，当前角色为{exists.role}")

    m = ProjectMember(project_id=project_id, user_id=req.user_id, role=req.role)
    db.add(m)
    db.commit()
    return success(data=MemberOut.model_validate(m).model_dump())


@router.get("/{project_id}/members")
def list_members(project_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()
    return success(data=[MemberOut.model_validate(m).model_dump() for m in members])


@router.delete("/{project_id}/members/{user_id}")
def remove_member(project_id: int, user_id: int,
                  db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """移除项目成员。项目所有者不能被移除，需先转移所有权。"""
    p = db.query(Project).filter(Project.project_id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    require_owner(db, user, project_id)
    if p.owner_id == user_id:
        raise HTTPException(status_code=409, detail="不能移除项目所有者")

    m = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="该用户不是项目成员")
    db.delete(m)
    db.commit()
    return success(data={"removed": user_id})


@router.put("/{project_id}/members/{user_id}")
def update_member_role(project_id: int, user_id: int, req: MemberRoleUpdate,
                       db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    """调整成员角色（仅 owner 可操作，不能修改所有者）。"""
    if req.role not in ALLOWED_MEMBER_ROLES:
        raise HTTPException(status_code=422, detail=f"角色非法，可选值: {sorted(ALLOWED_MEMBER_ROLES)}")
    p = db.query(Project).filter(Project.project_id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="项目不存在")
    require_owner(db, user, project_id)
    if p.owner_id == user_id:
        raise HTTPException(status_code=409, detail="不能修改项目所有者的角色")

    m = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="该用户不是项目成员")
    m.role = req.role
    db.commit()
    return success(data=MemberOut.model_validate(m).model_dump())
