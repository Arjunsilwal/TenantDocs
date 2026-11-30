from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Membership, Project, User
from app.security import ALGORITHM, create_access_token, hash_password

client = TestClient(app)
PASSWORD = "s3cret!"


@pytest.fixture
def alice():
    with SessionLocal() as db:
        db.execute(delete(User))
        db.execute(delete(Project))
        user = User(email="alice@acme.test", password_hash=hash_password(PASSWORD))
        project = Project(name="Acme")
        db.add_all([user, project])
        db.flush()
        db.add(Membership(user_id=user.id, project_id=project.id, role="admin"))
        db.commit()
        return user.id


def login(email="alice@acme.test", password=PASSWORD):
    return client.post("/auth/login", data={"username": email, "password": password})


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_correct_password_gets_token(alice):
    response = login()
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]


def test_login_email_is_case_insensitive(alice):
    assert login(email="Alice@Acme.test").status_code == 200


def test_wrong_password_is_401(alice):
    assert login(password="nope").status_code == 401


def test_unknown_email_is_401_same_as_wrong_password(alice):
    wrong, unknown = login(password="nope"), login(email="ghost@x.test")
    assert unknown.status_code == 401
    assert unknown.json() == wrong.json()


def test_me_returns_profile_and_projects(alice):
    token = login().json()["access_token"]
    body = client.get("/auth/me", headers=auth(token)).json()
    assert body["email"] == "alice@acme.test"
    assert body["is_superadmin"] is False
    assert [(p["name"], p["role"]) for p in body["projects"]] == [("Acme", "admin")]


def test_missing_token_is_401():
    assert client.get("/auth/me").status_code == 401


def test_expired_token_is_401(alice):
    token = create_access_token(alice, expires_delta=timedelta(seconds=-5))
    assert client.get("/auth/me", headers=auth(token)).status_code == 401


def test_tampered_token_is_401(alice):
    # Change sub to another id without re-signing with the real secret.
    token = create_access_token(alice)
    forged = jwt.encode({**jwt.decode(token, options={"verify_signature": False}), "sub": "999"},
                        "wrong-secret-key-wrong-secret-key-0000", ALGORITHM)
    assert client.get("/auth/me", headers=auth(forged)).status_code == 401
    assert client.get("/auth/me", headers=auth(token[:-2] + "xx")).status_code == 401


def test_token_for_deleted_user_is_401(alice):
    token = create_access_token(alice)
    with SessionLocal() as db:
        db.execute(delete(User))
        db.commit()
    assert client.get("/auth/me", headers=auth(token)).status_code == 401


def test_deactivated_user_is_rejected(alice):
    token = login().json()["access_token"]
    with SessionLocal() as db:
        db.get(User, alice).is_active = False
        db.commit()
    assert client.get("/auth/me", headers=auth(token)).status_code == 401
    assert login().status_code == 401


def test_secret_key_is_used_for_signing(alice):
    payload = jwt.decode(create_access_token(alice), settings.secret_key, algorithms=[ALGORITHM])
    assert payload["sub"] == str(alice)
