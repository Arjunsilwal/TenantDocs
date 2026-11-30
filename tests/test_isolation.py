"""Database-level isolation (plan cases 8 and 9, plus the traps from section 2.8).

These run as the restricted app role against real Postgres: RLS does not exist in mocks.
"""
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import OwnerSessionLocal, SessionLocal, tenant_session
from app.deps import tenant_db
from app.models import EMBEDDING_DIM, Chunk, Document, Project


@pytest.fixture
def two_projects(world):
    """world already created Acme/Globex; give each a document with two chunks."""
    ids = {}
    with OwnerSessionLocal() as db:
        for name in ("Acme", "Globex"):
            pid = world.ids[name]
            doc = Document(project_id=pid, filename=f"{name}.txt", content_type="text/plain",
                           size_bytes=1, status="ready")
            db.add(doc)
            db.flush()
            for i in range(2):
                db.add(Chunk(project_id=pid, document_id=doc.id, chunk_index=i,
                             text=f"{name} secret {i}", embedding=[0.0] * EMBEDDING_DIM))
            ids[name] = (pid, doc.id)
        db.commit()
    return ids


def test_api_role_is_not_superuser_and_cannot_bypass_rls():
    with SessionLocal() as db:
        who, is_super, bypass = db.execute(text(
            "SELECT current_user, r.rolsuper, r.rolbypassrls "
            "FROM pg_roles r WHERE r.rolname = current_user")).one()
    assert who == "tenantdocs_app"
    assert is_super is False and bypass is False


def test_rls_is_enabled_and_forced():
    with OwnerSessionLocal() as db:
        rows = db.execute(text(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE relname IN ('documents', 'chunks')")).all()
    assert {r.relname for r in rows} == {"documents", "chunks"}
    assert all(r.relrowsecurity and r.relforcerowsecurity for r in rows)


def test_no_where_clause_still_only_sees_own_project(two_projects):
    """Case 8: SELECT * FROM chunks with no WHERE only returns the current project."""
    acme, globex = two_projects["Acme"][0], two_projects["Globex"][0]
    with tenant_session(acme) as db:
        assert {r.project_id for r in db.execute(text("SELECT project_id FROM chunks"))} == {acme}
        assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 2
        assert {r.project_id for r in db.execute(text("SELECT project_id FROM documents"))} == {
            acme}
    with tenant_session(globex) as db:
        texts = [r.text for r in db.execute(text("SELECT text FROM chunks"))]
        assert texts and all(t.startswith("Globex") for t in texts)


def test_no_tenant_set_sees_nothing(two_projects):
    """Case 9: default deny."""
    with SessionLocal() as db:
        assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 0
        assert db.execute(text("SELECT count(*) FROM documents")).scalar() == 0


def test_nonexistent_or_garbage_tenant_sees_nothing(two_projects):
    with tenant_session(999_999) as db:
        assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 0
    with SessionLocal() as db:
        db.execute(text("SELECT set_config('app.project_id', '', true)"))
        assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 0


def test_cannot_insert_chunk_into_another_project(two_projects):
    acme = two_projects["Acme"][0]
    globex_pid, globex_doc = two_projects["Globex"]
    with pytest.raises(DBAPIError, match="row-level security"):
        with tenant_session(acme) as db:
            db.add(Chunk(project_id=globex_pid, document_id=globex_doc, chunk_index=9,
                         text="planted", embedding=[0.0] * EMBEDDING_DIM))
            db.flush()


def test_cannot_insert_document_into_another_project(two_projects):
    acme, globex = two_projects["Acme"][0], two_projects["Globex"][0]
    with pytest.raises(DBAPIError, match="row-level security"):
        with tenant_session(acme) as db:
            db.add(Document(project_id=globex, filename="x.txt", content_type="text/plain",
                            size_bytes=1))
            db.flush()


def test_cannot_update_or_delete_other_projects_rows(two_projects):
    acme = two_projects["Acme"][0]
    with tenant_session(acme) as db:
        assert db.execute(text("UPDATE chunks SET text = 'pwned' WHERE project_id <> :p"),
                          {"p": acme}).rowcount == 0
        assert db.execute(text("DELETE FROM documents WHERE project_id <> :p"),
                          {"p": acme}).rowcount == 0
    with OwnerSessionLocal() as db:
        assert db.execute(text("SELECT count(*) FROM chunks WHERE text = 'pwned'")).scalar() == 0
        assert db.execute(text("SELECT count(*) FROM documents")).scalar() == 2


def test_tenant_does_not_leak_to_next_user_of_the_connection(two_projects):
    """SET LOCAL semantics: after a tenant session, the pooled connection is unscoped."""
    acme = two_projects["Acme"][0]
    for _ in range(5):
        with tenant_session(acme) as db:
            assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 2
        with SessionLocal() as db:
            assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 0


def test_tenant_survives_a_mid_session_commit(two_projects):
    acme = two_projects["Acme"][0]
    with tenant_session(acme) as db:
        db.execute(text("UPDATE documents SET error = 'seen' WHERE id = :i"),
                   {"i": two_projects["Acme"][1]})
        db.commit()  # starts a new transaction: the tenant must be re-applied
        assert db.execute(text("SELECT count(*) FROM chunks")).scalar() == 2


def test_orm_queries_are_scoped_too(two_projects):
    acme = two_projects["Acme"][0]
    with tenant_session(acme) as db:
        assert db.query(Chunk).count() == 2
        assert db.query(Document).count() == 1
        # tables without RLS are untouched (auth data must be readable pre-tenant)
        assert db.query(Project).count() >= 2


# ---- request level: membership check, then the scoped session ----

probe = FastAPI()


@probe.get("/projects/{project_id}/chunk-count")
def chunk_count(db: Annotated[Session, Depends(tenant_db("member"))]):
    # Deliberately no project filter: only RLS stands between this and every tenant.
    return {"count": db.execute(text("SELECT count(*) FROM chunks")).scalar()}


def test_tenant_db_dependency_scopes_request(world, two_projects):
    c = TestClient(probe)
    url = f"/projects/{world.ids['Acme']}/chunk-count"
    assert c.get(url, headers=world.headers("bob")).json() == {"count": 2}
    assert c.get(url, headers=world.headers("gina")).status_code == 403
    assert c.get(url).status_code == 401
