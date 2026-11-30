"""Background job: load -> chunk -> embed -> store. Runs in its own tenant session."""
import logging
from pathlib import Path

from app import storage
from app.db import tenant_session
from app.models import Chunk, Document
from app.rag import embeddings
from app.rag.chunking import chunk_pages
from app.rag.loaders import load_bytes

log = logging.getLogger(__name__)
BATCH = 32


def ingest_document(project_id: int, document_id: int) -> None:
    """Opens its own tenant_session(project_id), so RLS also checks every chunk insert:
    a buggy job still cannot write into another project."""
    try:
        with tenant_session(project_id) as db:
            doc = db.query(Document).filter_by(id=document_id, project_id=project_id).first()
            if doc is None:  # deleted before the job ran
                return
            try:
                pages = load_bytes(
                    storage.read(project_id, document_id), Path(doc.filename).suffix.lower()
                )
                chunks = chunk_pages(pages)
                if not chunks:
                    raise ValueError("No extractable text found in the file")
                vectors: list[list[float]] = []
                for i in range(0, len(chunks), BATCH):
                    vectors += embeddings.embed([c.text for c in chunks[i : i + BATCH]])
                db.add_all(
                    Chunk(project_id=project_id, document_id=document_id, chunk_index=i,
                          text=c.text, section=c.section, page=c.page, embedding=v)
                    for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
                )
                doc.status, doc.num_chunks, doc.error = "ready", len(chunks), None
            except Exception as exc:  # noqa: BLE001 - any failure is recorded on the document
                db.rollback()
                doc = db.query(Document).filter_by(id=document_id, project_id=project_id).first()
                if doc is not None:
                    doc.status, doc.error = "failed", str(exc)[:500]
    except Exception:
        log.exception("ingestion crashed for document %s", document_id)
