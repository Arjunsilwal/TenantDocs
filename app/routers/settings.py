from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings as server_settings
from app.db import get_db
from app.deps import require_role
from app.models import Membership, Project
from app.rag.llm import AVAILABLE_MODELS
from app.schemas import ModelOption, ProjectSettings, ProjectSettingsUpdate

router = APIRouter(prefix="/projects/{project_id}", tags=["settings"])

AdminMembership = Annotated[Membership, Depends(require_role("admin"))]
DB = Annotated[Session, Depends(get_db)]


def _view(project: Project) -> ProjectSettings:
    return ProjectSettings(
        llm_model=project.llm_model or server_settings.llm_model,
        is_default=project.llm_model is None,
        available_models=[ModelOption(id=k, label=v) for k, v in AVAILABLE_MODELS.items()],
    )


@router.get("/settings", response_model=ProjectSettings)
def get_settings(project_id: int, _admin: AdminMembership, db: DB) -> ProjectSettings:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return _view(project)


@router.put("/settings", response_model=ProjectSettings)
def update_settings(
    project_id: int, body: ProjectSettingsUpdate, _admin: AdminMembership, db: DB
) -> ProjectSettings:
    """Project admin picks which Claude model answers this company's questions."""
    if body.llm_model not in AVAILABLE_MODELS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Unknown model. Choose one of: {', '.join(AVAILABLE_MODELS)}",
        )
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    project.llm_model = body.llm_model
    db.commit()
    return _view(project)
