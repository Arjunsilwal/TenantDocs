from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, require_superadmin
from app.models import Membership, Project, User
from app.schemas import (
    MemberAdd,
    MemberCreate,
    MemberListItem,
    MemberOut,
    ProjectCreate,
    ProjectOut,
    UserCreate,
    UserOut,
)
from app.security import hash_password

router = APIRouter(tags=["admin"])


@router.post(
    "/admin/projects",
    response_model=ProjectOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_superadmin)],
)
def create_project(body: ProjectCreate, db: Annotated[Session, Depends(get_db)]) -> Project:
    project = Project(name=body.name)
    db.add(project)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Project name already exists") from None
    return project


@router.post(
    "/admin/users",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_superadmin)],
)
def create_user(body: UserCreate, db: Annotated[Session, Depends(get_db)]) -> User:
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        is_superadmin=body.is_superadmin,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    return user


def _require_project_admin(db: Session, caller: User, project_id: int) -> None:
    """403 unless the caller is that project's admin (or a super admin)."""
    if caller.is_superadmin:
        return
    membership = db.get(Membership, (caller.id, project_id))
    if membership is None or membership.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden")


@router.get("/projects/{project_id}/members", response_model=list[MemberListItem])
def list_members(
    project_id: int,
    caller: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MemberListItem]:
    """The company's user base: only members of THIS project, visible to its admin."""
    _require_project_admin(db, caller, project_id)
    rows = db.execute(
        select(User.id, User.email, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.project_id == project_id)
        .order_by(User.email)
    ).all()
    return [MemberListItem(user_id=r.id, email=r.email, role=r.role) for r in rows]


@router.post(
    "/projects/{project_id}/users",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
)
def create_member(
    project_id: int,
    body: MemberCreate,
    caller: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Membership:
    """A company admin creates a login for a new standard user inside their own company.
    The person can sign in straight away. The role is always `member`."""
    _require_project_admin(db, caller, project_id)
    if db.get(Project, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    user = User(email=body.email.lower(), password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    membership = Membership(user_id=user.id, project_id=project_id, role="member")
    db.add(membership)
    db.commit()
    return membership


@router.post(
    "/projects/{project_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    project_id: int,
    body: MemberAdd,
    caller: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Membership:
    """Super admin, or that project's admin. Only a super admin may grant `admin`."""
    if not caller.is_superadmin:
        caller_membership = db.get(Membership, (caller.id, project_id))
        if caller_membership is None or caller_membership.role != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden")
        if body.role == "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a super admin can grant admin")

    if db.get(Project, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if db.get(Membership, (target.id, project_id)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "User is already a member")

    membership = Membership(user_id=target.id, project_id=project_id, role=body.role)
    db.add(membership)
    db.commit()
    return membership
