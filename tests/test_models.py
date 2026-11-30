import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import EMBEDDING_DIM, Chunk, Document, Project


def test_insert_and_read_project(db):
    db.add(Project(name="Model-Test-Project"))
    db.commit()
    found = db.scalar(select(Project.name).where(Project.name == "Model-Test-Project"))
    assert found == "Model-Test-Project"


def _doc(db, project):
    doc = Document(project_id=project.id, filename="a.txt", content_type="text/plain",
                   size_bytes=1)
    db.add(doc)
    db.flush()
    return doc


def test_chunk_project_must_match_document_project(db):
    a, b = Project(name="P-A"), Project(name="P-B")
    db.add_all([a, b])
    db.flush()
    doc = _doc(db, a)
    db.add(Chunk(project_id=b.id, document_id=doc.id, chunk_index=0, text="x",
                 embedding=[0.0] * EMBEDDING_DIM))
    with pytest.raises(IntegrityError):
        db.flush()


def test_deleting_document_cascades_to_chunks(db):
    p = Project(name="P-C")
    db.add(p)
    db.flush()
    doc = _doc(db, p)
    db.add(Chunk(project_id=p.id, document_id=doc.id, chunk_index=0, text="hello world",
                 embedding=[0.0] * EMBEDDING_DIM))
    db.flush()
    assert db.scalar(select(Chunk.tsv).where(Chunk.document_id == doc.id)) is not None
    db.delete(doc)
    db.flush()
    assert db.scalars(select(Chunk).where(Chunk.document_id == doc.id)).all() == []
