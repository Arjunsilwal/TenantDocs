import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import OwnerSessionLocal, owner_engine


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    """Rebuild the schema from migrations against the real Postgres."""
    with owner_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    yield


@pytest.fixture
def db():
    session = OwnerSessionLocal()  # owner: schema/constraint tests, bypasses RLS
    try:
        yield session
    finally:
        session.rollback()
        session.close()


PASSWORD = "s3cret-pass!"


@pytest.fixture
def world():
    """Fresh cast from the plan: root (super admin), alice (admin of Acme), bob (member of
    Acme), gina (admin of Globex), carol (no projects). Returns ids and a login helper."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import Membership, Project, User
    from app.security import hash_password

    with OwnerSessionLocal() as db:
        db.execute(text("TRUNCATE users, projects RESTART IDENTITY CASCADE"))
        users = {
            name: User(email=f"{name}@test.dev", password_hash=hash_password(PASSWORD),
                       is_superadmin=(name == "root"))
            for name in ("root", "alice", "bob", "gina", "carol")
        }
        projects = {name: Project(name=name) for name in ("Acme", "Globex")}
        db.add_all([*users.values(), *projects.values()])
        db.flush()
        for user, project, role in (("alice", "Acme", "admin"), ("bob", "Acme", "member"),
                                    ("gina", "Globex", "admin")):
            db.add(Membership(user_id=users[user].id, project_id=projects[project].id,
                              role=role))
        db.commit()
        ids = {**{k: u.id for k, u in users.items()}, **{k: p.id for k, p in projects.items()}}

    client = TestClient(app)

    def headers(name: str) -> dict[str, str]:
        r = client.post("/auth/login", data={"username": f"{name}@test.dev",
                                             "password": PASSWORD})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return type("World", (), {"ids": ids, "client": client, "headers": staticmethod(headers)})


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    """Tests never download or run the real model: deterministic fake vectors instead."""
    import hashlib

    from app.models import EMBEDDING_DIM
    from app.rag import embeddings

    def fake_embed(texts):
        out = []
        for t in texts:
            seed = hashlib.sha256(t.encode()).digest()
            out.append([seed[i % len(seed)] / 255.0 for i in range(EMBEDDING_DIM)])
        return out

    monkeypatch.setattr(embeddings, "embed", fake_embed)


@pytest.fixture(autouse=True)
def tmp_storage(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "storage"))
    return tmp_path / "storage"
