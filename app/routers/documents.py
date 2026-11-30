import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import storage
from app.config import settings
from app.deps import tenant_db
from app.models import Document
from app.rag.ingest import ingest_document
from app.rag.loaders import ALLOWED_EXTENSIONS, CONTENT_TYPES
from app.schemas import DocumentOut

# Every endpoint here is admin-only for the project in the URL; `tenant_db("admin")` does
# the 401/403 checks first, then hands over a session where RLS is scoped to the project.
router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])
AdminDB = Annotated[Session, Depends(tenant_db("admin"))]


def _clean_filename(raw: str | None) -> str:
    """The name is kept only as data (never used in a path); strip directories anyway."""
    name = re.split(r"[\\/]", raw or "")[-1].strip().replace("\x00", "")
    return (name or "upload")[:500]


def _get_document(db: Session, project_id: int, document_id: int) -> Document:
    """Always `id AND project_id`; anything outside this project is a 404, never a 403,
    so the API never confirms that another project's document exists."""
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.project_id == project_id)
    )
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.post("", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
def upload_document(
    project_id: int,
    file: UploadFile,
    background: BackgroundTasks,
    db: AdminDB,
) -> Document:
    filename = _clean_filename(file.filename)
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only .pdf, .md and .txt files are allowed"
        )
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"File larger than {settings.max_upload_bytes // (1024 * 1024)} MB",
        )

    doc = Document(
        project_id=project_id,
        filename=filename,
        content_type=CONTENT_TYPES[extension],  # from the extension, not the client's claim
        size_bytes=len(data),
        status="processing",
    )
    db.add(doc)
    db.flush()  # gives us the id used as the on-disk name
    try:
        storage.save(project_id, doc.id, data)
        db.commit()  # the row must be visible to the background job's own session
    except Exception:
        db.rollback()
        storage.delete(project_id, doc.id)
        raise
    background.add_task(ingest_document, project_id, doc.id)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(project_id: int, db: AdminDB) -> list[Document]:
    return list(
        db.scalars(
            select(Document).where(Document.project_id == project_id).order_by(Document.id)
        )
    )


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(project_id: int, document_id: int, db: AdminDB) -> Document:
    return _get_document(db, project_id, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(project_id: int, document_id: int, db: AdminDB) -> None:
    doc = _get_document(db, project_id, document_id)
    db.delete(doc)  # chunks go with it (ON DELETE CASCADE): no orphaned vectors
    db.commit()
    storage.delete(project_id, document_id)
