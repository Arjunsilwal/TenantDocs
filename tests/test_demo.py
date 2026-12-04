"""Seed + the cross-tenant demo, end to end against the real app and database."""
import hashlib
import math
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.db import OwnerSessionLocal
from app.main import app
from app.models import EMBEDDING_DIM
from app.rag import embeddings, llm
from scripts import demo_isolation, seed

STOP = {"the", "a", "an", "of", "is", "do", "does", "how", "what", "to", "in", "and", "for",
        "per", "at", "are", "be", "on", "by", "it", "its", "as", "or", "up"}


def bow_embed(texts):
    """Bag-of-words hashing embedder: texts sharing words get a high cosine similarity."""
    out = []
    for t in texts:
        vec = [0.0] * EMBEDDING_DIM
        for w in re.findall(r"[a-z0-9]+", t.lower()):
            if w not in STOP:
                vec[int(hashlib.md5(w.encode()).hexdigest(), 16) % EMBEDDING_DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        out.append([x / norm for x in vec])
    return out


def quoting_llm(system, user, model=None, provider=None, api_key=None):
    first = re.search(r'<document index="(\d+)".*?>\n(.*?)\n</document>', user, re.S)
    return f"{first.group(2).strip()} [{first.group(1)}]"


@pytest.fixture
def fresh_demo(monkeypatch):
    monkeypatch.setattr(embeddings, "embed", bow_embed)
    monkeypatch.setattr(settings, "min_similarity", 0.3)
    with OwnerSessionLocal() as db:
        db.execute(text("TRUNCATE users, projects RESTART IDENTITY CASCADE"))
        db.commit()
    return TestClient(app)


def test_seed_is_idempotent_and_ingests_sample_data(fresh_demo):
    ids = seed.seed(fresh_demo, log=lambda *_: None)
    again = seed.seed(fresh_demo, log=lambda *_: None)
    assert ids == again and set(ids) == {"Acme", "Globex"}
    with OwnerSessionLocal() as db:
        docs = db.execute(text("SELECT p.name, d.filename, d.status FROM documents d "
                               "JOIN projects p ON p.id = d.project_id ORDER BY 1, 2")).all()
        users = db.execute(text("SELECT count(*) FROM users")).scalar()
    assert [tuple(r) for r in docs] == [
        ("Acme", "benefits.txt", "ready"), ("Acme", "handbook.md", "ready"),
        ("Globex", "handbook.md", "ready"), ("Globex", "roadmap.txt", "ready")]
    assert users == 5


def test_every_cross_tenant_attempt_is_blocked(fresh_demo, monkeypatch):
    monkeypatch.setattr(llm, "generate", quoting_llm)
    seed.seed(fresh_demo, log=lambda *_: None)
    rows = demo_isolation.run(fresh_demo)
    report = demo_isolation.render(rows)
    assert all(r.result == "PASS" for r in rows), report
    assert len(rows) == 12 and "12/12 isolation checks passed" in report
    assert "no Globex sources" in report and "25 days" in report


def test_demo_reports_skip_not_pass_without_an_llm_key(fresh_demo, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    seed.seed(fresh_demo, log=lambda *_: None)
    rows = demo_isolation.run(fresh_demo)
    pto = rows[0]
    assert pto.result == "SKIP" and "ANTHROPIC_API_KEY" in pto.note
    assert not any(r.result == "FAIL" for r in rows)
    assert "11/11 isolation checks passed (1 skipped)" in demo_isolation.render(rows)


def test_demo_detects_a_leak(fresh_demo, monkeypatch):
    """The demo must FAIL if isolation is broken: simulate a broken Acme membership check."""
    monkeypatch.setattr(llm, "generate", quoting_llm)
    seed.seed(fresh_demo, log=lambda *_: None)
    with OwnerSessionLocal() as db:  # bob wrongly becomes an admin of Globex too
        db.execute(text("INSERT INTO memberships SELECT u.id, p.id, 'member' FROM users u, "
                        "projects p WHERE u.email = 'bob@acme.dev' AND p.name = 'Globex'"))
        db.commit()
    rows = demo_isolation.run(fresh_demo)
    failed = [r.action for r in rows if r.result == "FAIL"]
    assert "ask Globex: PTO days?" in failed
