"""Uploaded files live under storage/<project_id>/<document_id>.

The name on disk is generated from ids only; the user's file name is kept as data in the
database and never touches the filesystem path (no ../ tricks)."""
from pathlib import Path

from app.config import settings


def _path(project_id: int, document_id: int) -> Path:
    return Path(settings.storage_dir) / str(int(project_id)) / str(int(document_id))


def save(project_id: int, document_id: int, data: bytes) -> None:
    path = _path(project_id, document_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def read(project_id: int, document_id: int) -> bytes:
    return _path(project_id, document_id).read_bytes()


def delete(project_id: int, document_id: int) -> None:
    _path(project_id, document_id).unlink(missing_ok=True)
