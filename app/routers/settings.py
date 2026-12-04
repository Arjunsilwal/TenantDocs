import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crypto
from app.config import settings as server_settings
from app.db import get_db
from app.deps import require_role
from app.models import Membership, Project
from app.rag import llm
from app.rag.llm import AVAILABLE_MODELS, PROVIDERS
from app.schemas import (
    ConnectionResult,
    ModelOption,
    ProjectSettings,
    ProjectSettingsUpdate,
    ProviderOption,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["settings"])

AdminMembership = Annotated[Membership, Depends(require_role("admin"))]
DB = Annotated[Session, Depends(get_db)]
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")


def _own_key_hint(project: Project) -> str | None:
    if not project.llm_api_key_encrypted:
        return None
    try:
        return crypto.key_hint(crypto.decrypt(project.llm_api_key_encrypted))
    except crypto.KeyUnreadable:
        return "unreadable: please re-enter"


def _view(project: Project) -> ProjectSettings:
    return ProjectSettings(
        provider=project.llm_provider or "default",
        llm_model=project.llm_model or server_settings.llm_model,
        is_default=project.llm_model is None,
        has_own_key=project.llm_api_key_encrypted is not None,
        key_hint=_own_key_hint(project),
        available_models=[ModelOption(id=k, label=v) for k, v in AVAILABLE_MODELS.items()],
        providers=[
            ProviderOption(id=k, label=v["label"], models=v["models"])
            for k, v in PROVIDERS.items()
        ],
    )


def _get_project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return project


def _validated(body: ProjectSettingsUpdate, project: Project) -> tuple[str | None, str, str | None]:
    """Returns (provider or None for the platform default, model, plaintext key or None to
    keep/clear). Raises 422 for anything not acceptable."""
    bad = HTTPException
    if body.provider == "default":
        if body.llm_model not in AVAILABLE_MODELS:
            raise bad(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Unknown model. Choose one of: {', '.join(AVAILABLE_MODELS)}",
            )
        return None, body.llm_model, None
    if body.provider not in PROVIDERS:
        raise bad(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown provider")
    if not MODEL_RE.match(body.llm_model):
        raise bad(status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter a valid model name")
    key = (body.api_key or "").strip() or None
    if key is None:
        # Keeping the stored key is only allowed for the same provider it was saved for.
        if project.llm_api_key_encrypted is None or project.llm_provider != body.provider:
            raise bad(status.HTTP_422_UNPROCESSABLE_CONTENT, "Paste your API key for this provider")
    elif len(key) < 8 or any(c.isspace() for c in key):
        raise bad(status.HTTP_422_UNPROCESSABLE_CONTENT, "That does not look like an API key")
    return body.provider, body.llm_model, key


@router.get("/settings", response_model=ProjectSettings)
def get_settings(project_id: int, _admin: AdminMembership, db: DB) -> ProjectSettings:
    return _view(_get_project(db, project_id))


@router.put("/settings", response_model=ProjectSettings)
def update_settings(
    project_id: int, body: ProjectSettingsUpdate, _admin: AdminMembership, db: DB
) -> ProjectSettings:
    """Project admin picks how this company's questions are answered: the platform's Claude
    (default) or their own provider + API key. The key is stored encrypted and never returned."""
    project = _get_project(db, project_id)
    provider, model, key = _validated(body, project)
    project.llm_provider = provider
    project.llm_model = model
    if provider is None:
        project.llm_api_key_encrypted = None  # back to the platform default: drop the key
    elif key is not None:
        project.llm_api_key_encrypted = crypto.encrypt(key)
    db.commit()
    return _view(project)


@router.post("/settings/test", response_model=ConnectionResult)
def test_settings(
    project_id: int, body: ProjectSettingsUpdate, _admin: AdminMembership, db: DB
) -> ConnectionResult:
    """Try the given provider/model/key with one tiny request, without saving anything."""
    project = _get_project(db, project_id)
    provider, model, key = _validated(body, project)
    if provider is not None and key is None:
        try:
            key = crypto.decrypt(project.llm_api_key_encrypted)
        except crypto.KeyUnreadable:
            return ConnectionResult(ok=False, message="Stored key is unreadable: re-enter it.")
    try:
        llm.generate("Reply with the single word OK.", "ping", model=model,
                     provider=provider, api_key=key)
    except llm.LLMUnavailable as exc:
        return ConnectionResult(ok=False, message=str(exc))
    return ConnectionResult(ok=True, message="Connection works.")
