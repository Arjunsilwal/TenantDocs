from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.deps import require_role
from app.models import Membership

# A tiny app that mounts require_role on one admin-only and one member-level route,
# so the matrix is tested independently of the real endpoints.
probe = FastAPI()


@probe.get("/projects/{project_id}/admin-thing")
def admin_thing(m: Annotated[Membership, Depends(require_role("admin"))]):
    return {"role": m.role}


@probe.get("/projects/{project_id}/member-thing")
def member_thing(m: Annotated[Membership, Depends(require_role("member"))]):
    return {"role": m.role}


# (user, project, route, expected status)
MATRIX = [
    ("alice", "Acme", "admin-thing", 200),
    ("alice", "Acme", "member-thing", 200),
    ("bob", "Acme", "admin-thing", 403),
    ("bob", "Acme", "member-thing", 200),
    ("gina", "Acme", "admin-thing", 403),   # admin elsewhere is nobody here
    ("gina", "Acme", "member-thing", 403),
    ("alice", "Globex", "admin-thing", 403),
    ("alice", "Globex", "member-thing", 403),
    ("carol", "Acme", "admin-thing", 403),  # no memberships at all
    ("carol", "Acme", "member-thing", 403),
    ("root", "Acme", "admin-thing", 403),   # super admin manages the platform, not content
]


@pytest.mark.parametrize("user,project,route,expected", MATRIX)
def test_role_matrix(world, user, project, route, expected):
    r = TestClient(probe).get(
        f"/projects/{world.ids[project]}/{route}", headers=world.headers(user)
    )
    assert r.status_code == expected


def test_no_token_is_401_not_403(world):
    r = TestClient(probe).get(f"/projects/{world.ids['Acme']}/member-thing")
    assert r.status_code == 401


def test_removed_member_loses_access_immediately(world):
    from sqlalchemy import delete

    from app.db import SessionLocal

    headers = world.headers("bob")  # token stays valid; membership is what changes
    url = f"/projects/{world.ids['Acme']}/member-thing"
    assert TestClient(probe).get(url, headers=headers).status_code == 200
    with SessionLocal() as db:
        db.execute(delete(Membership).where(Membership.user_id == world.ids["bob"]))
        db.commit()
    assert TestClient(probe).get(url, headers=headers).status_code == 403


# ---- real admin endpoints ----

def test_only_superadmin_creates_projects_and_users(world):
    c = world.client
    body_p, body_u = {"name": "Initech"}, {"email": "n@test.dev", "password": "longenough1"}
    for who in ("alice", "bob", "carol"):
        assert c.post("/admin/projects", json=body_p, headers=world.headers(who)).status_code == 403
        assert c.post("/admin/users", json=body_u, headers=world.headers(who)).status_code == 403
    assert c.post("/admin/projects", json=body_p).status_code == 401
    assert c.post("/admin/projects", json=body_p, headers=world.headers("root")).status_code == 201
    assert c.post("/admin/users", json=body_u, headers=world.headers("root")).status_code == 201


def test_duplicates_are_409_and_short_password_is_422(world):
    h = world.headers("root")
    assert world.client.post("/admin/projects", json={"name": "Acme"}, headers=h).status_code == 409
    dup = {"email": "ALICE@test.dev", "password": "longenough1"}
    assert world.client.post("/admin/users", json=dup, headers=h).status_code == 409
    short = {"email": "x@test.dev", "password": "short"}
    assert world.client.post("/admin/users", json=short, headers=h).status_code == 422


def add_member(world, caller, project, email, role="member"):
    return world.client.post(
        f"/projects/{world.ids[project]}/members",
        json={"email": email, "role": role},
        headers=world.headers(caller),
    )


def test_project_admin_can_add_members_to_own_project(world):
    assert add_member(world, "alice", "Acme", "carol@test.dev").status_code == 201
    projects = world.client.get("/projects", headers=world.headers("carol")).json()
    assert projects[0]["role"] == "member"


def test_project_admin_cannot_grant_admin(world):
    assert add_member(world, "alice", "Acme", "carol@test.dev", "admin").status_code == 403


def test_superadmin_can_grant_admin(world):
    assert add_member(world, "root", "Acme", "carol@test.dev", "admin").status_code == 201


def test_member_and_outsiders_cannot_add_members(world):
    assert add_member(world, "bob", "Acme", "carol@test.dev").status_code == 403
    assert add_member(world, "gina", "Acme", "carol@test.dev").status_code == 403  # other tenant
    assert add_member(world, "carol", "Acme", "carol@test.dev").status_code == 403


def test_add_member_errors(world):
    assert add_member(world, "alice", "Acme", "bob@test.dev").status_code == 409
    assert add_member(world, "alice", "Acme", "ghost@test.dev").status_code == 404
    assert world.client.post("/projects/9999/members", json={"email": "bob@test.dev"},
                             headers=world.headers("root")).status_code == 404


def test_projects_lists_only_your_own(world):
    names = lambda who: [p["name"] for p in world.client.get(  # noqa: E731
        "/projects", headers=world.headers(who)).json()]
    assert names("alice") == ["Acme"]
    assert names("gina") == ["Globex"]
    assert names("carol") == []
