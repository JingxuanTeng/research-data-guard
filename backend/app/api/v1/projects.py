"""项目接口"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.sys_user import SysUser
from app.models.project import Project, ProjectMember
from app.schemas.project import ProjectCreate, ProjectOut, MemberAdd, MemberOut
from app.schemas.common import success

router = APIRouter(prefix="/projects", tags=["项目"])


@router.get("")
def list_projects(db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    projects = db.query(Project).join(ProjectMember, ProjectMember.project_id == Project.project_id) \
        .filter(ProjectMember.user_id == user.user_id).all()
    return success(data=[ProjectOut.model_validate(p).model_dump() for p in projects])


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


@router.post("/{project_id}/members")
def add_member(project_id: int, req: MemberAdd, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    m = ProjectMember(project_id=project_id, user_id=req.user_id, role=req.role)
    db.add(m)
    db.commit()
    return success(data=MemberOut.model_validate(m).model_dump())


@router.get("/{project_id}/members")
def list_members(project_id: int, db: Session = Depends(get_db), user: SysUser = Depends(get_current_user)):
    members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()
    return success(data=[MemberOut.model_validate(m).model_dump() for m in members])
