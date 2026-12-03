from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Membership, Project, User
from app.schemas import Me, ProjectRole, SignupRequest, Token
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
) -> Token:
    """Email goes in the form's `username` field (OAuth2 convention)."""
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    ok = verify_password(form.password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.id))


@router.post("/signup", response_model=Token, status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, db: Annotated[Session, Depends(get_db)]) -> Token:
    """Self-service onboarding: a new company admin. Creates the user, a brand-new project
    (their own empty knowledge base) and an admin membership in one transaction, then logs
    them in. They can never get into any other company: they are a member of this one only."""
    email = body.email.lower()
    name = body.company_name.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Company name is required")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    if db.scalar(select(Project.id).where(Project.name == name)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Company name already taken")
    user = User(email=email, password_hash=hash_password(body.password))
    project = Project(name=name)
    db.add_all([user, project])
    try:
        db.flush()
        db.add(Membership(user_id=user.id, project_id=project.id, role="admin"))
        db.commit()
    except IntegrityError:  # lost a race with a concurrent signup
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Email or company name already in use"
        ) from None
    return Token(access_token=create_access_token(user.id))


def my_projects(db: Session, user_id: int) -> list[ProjectRole]:
    """Only the projects this user belongs to, with their role."""
    rows = db.execute(
        select(Project.id, Project.name, Membership.role)
        .join(Membership, Membership.project_id == Project.id)
        .where(Membership.user_id == user_id)
        .order_by(Project.id)
    ).all()
    return [ProjectRole(project_id=r.id, name=r.name, role=r.role) for r in rows]


@router.get("/me", response_model=Me)
def me(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Me:
    return Me(
        id=user.id,
        email=user.email,
        is_superadmin=user.is_superadmin,
        projects=my_projects(db, user.id),
    )
