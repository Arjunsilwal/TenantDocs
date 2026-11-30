from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.db import get_db, tenant_session
from app.models import Membership, User
from app.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Authentication: valid, unexpired token and an existing, active user, else 401."""
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    user_id = decode_access_token(token)
    if user_id is None:
        raise unauthorized
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_superadmin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_superadmin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Super admin only")
    return user


def require_role(role: str):
    """Authorization: the user must belong to {project_id} with at least `role`.

    The membership is read from the database on every request (never from the token),
    so removing someone takes effect immediately. Not a member, or too low a role: 403.
    Roles: "member" (admins also pass) and "admin".
    """
    if role not in ("admin", "member"):
        raise ValueError(f"unknown role {role!r}")

    def checker(
        project_id: int,
        user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> Membership:
        membership = db.get(Membership, (user.id, project_id))
        if membership is None or (role == "admin" and membership.role != "admin"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden")
        return membership

    return checker


def tenant_db(role: str):
    """Membership + role check (layer 2), then a DB session scoped to {project_id} (layer 4).

    Use as `db: Session = Depends(tenant_db("member"))`. The 401/403 happen before any
    tenant data is touched, and every query in the request runs with RLS applied.
    """
    check = require_role(role)

    def dependency(
        project_id: int,
        _membership: Annotated[Membership, Depends(check)],
    ) -> Iterator[Session]:
        with tenant_session(project_id) as session:
            yield session

    return dependency
