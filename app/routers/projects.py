from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.routers.auth import my_projects
from app.schemas import ProjectRole

router = APIRouter(tags=["projects"])


@router.get("/projects", response_model=list[ProjectRole])
def list_projects(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectRole]:
    """Lists only the projects you belong to."""
    return my_projects(db, user.id)
