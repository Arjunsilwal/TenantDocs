"""Self-service company sign-up and admins creating their own users."""
from tests.conftest import PASSWORD

SIGNUP = {"email": "new@corp.dev", "password": "long-enough-pw", "company_name": "NewCorp"}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup(client, **overrides):
    return client.post("/auth/signup", json={**SIGNUP, **overrides})


def test_signup_creates_company_and_admin(world):
    r = _signup(world.client)
    assert r.status_code == 201
    me = world.client.get("/auth/me", headers=_bearer(r.json()["access_token"])).json()
    assert me["email"] == "new@corp.dev"
    assert me["is_superadmin"] is False
    assert [(p["name"], p["role"]) for p in me["projects"]] == [("NewCorp", "admin")]


def test_signup_duplicates_rejected(world):
    assert _signup(world.client).status_code == 201
    assert _signup(world.client, company_name="Other").status_code == 409  # same email
    assert _signup(world.client, email="x@corp.dev").status_code == 409  # same company
    assert _signup(world.client, email="alice@test.dev", company_name="Z").status_code == 409


def test_signup_validation(world):
    assert _signup(world.client, password="short").status_code == 422
    assert _signup(world.client, email="not-an-email").status_code == 422
    assert _signup(world.client, company_name="   ").status_code == 422


def test_signup_never_grants_superadmin_or_other_companies(world):
    # Extra fields a client sends are ignored: no way to ask for super admin or Acme.
    r = world.client.post(
        "/auth/signup",
        json={**SIGNUP, "is_superadmin": True, "project_id": world.ids["Acme"]},
    )
    me = world.client.get("/auth/me", headers=_bearer(r.json()["access_token"])).json()
    assert me["is_superadmin"] is False
    assert [p["name"] for p in me["projects"]] == ["NewCorp"]
    denied = world.client.get(
        f"/projects/{world.ids['Acme']}/documents", headers=_bearer(r.json()["access_token"])
    )
    assert denied.status_code == 403


def test_admin_creates_user_who_can_log_in_immediately(world):
    token = _signup(world.client).json()["access_token"]
    pid = world.client.get("/auth/me", headers=_bearer(token)).json()["projects"][0]["project_id"]

    r = world.client.post(
        f"/projects/{pid}/users",
        json={"email": "Staff@Corp.dev", "password": "staff-password"},
        headers=_bearer(token),
    )
    assert r.status_code == 201 and r.json()["role"] == "member"

    login = world.client.post(
        "/auth/login", data={"username": "staff@corp.dev", "password": "staff-password"}
    )
    assert login.status_code == 200
    me = world.client.get("/auth/me", headers=_bearer(login.json()["access_token"])).json()
    assert [(p["project_id"], p["role"]) for p in me["projects"]] == [(pid, "member")]

    members = world.client.get(f"/projects/{pid}/members", headers=_bearer(token)).json()
    assert {(m["email"], m["role"]) for m in members} == {
        ("new@corp.dev", "admin"),
        ("staff@corp.dev", "member"),
    }


def test_standard_user_cannot_create_users_or_list_members(world):
    acme = world.ids["Acme"]
    body = {"email": "x@test.dev", "password": "long-enough-pw"}
    bob = world.headers("bob")
    assert world.client.post(f"/projects/{acme}/users", json=body, headers=bob).status_code == 403
    assert world.client.get(f"/projects/{acme}/members", headers=bob).status_code == 403


def test_admin_cannot_create_users_in_another_company(world):
    body = {"email": "x@test.dev", "password": "long-enough-pw"}
    alice = world.headers("alice")
    globex = world.ids["Globex"]
    created = world.client.post(f"/projects/{globex}/users", json=body, headers=alice)
    assert created.status_code == 403
    assert world.client.get(f"/projects/{globex}/members", headers=alice).status_code == 403


def test_create_user_duplicate_email_and_unauthenticated(world):
    acme = world.ids["Acme"]
    alice = world.headers("alice")
    dup = {"email": "bob@test.dev", "password": PASSWORD}
    assert world.client.post(f"/projects/{acme}/users", json=dup, headers=alice).status_code == 409
    assert world.client.post(f"/projects/{acme}/users", json=dup).status_code == 401


def test_each_company_sees_only_its_own_users(world):
    a = _signup(world.client, email="a@one.dev", company_name="One").json()["access_token"]
    b = _signup(world.client, email="b@two.dev", company_name="Two").json()["access_token"]

    def pid(token):
        return world.client.get("/auth/me", headers=_bearer(token)).json()["projects"][0][
            "project_id"
        ]

    world.client.post(
        f"/projects/{pid(a)}/users",
        json={"email": "u1@one.dev", "password": "long-enough-pw"},
        headers=_bearer(a),
    )
    emails = {
        m["email"]
        for m in world.client.get(f"/projects/{pid(b)}/members", headers=_bearer(b)).json()
    }
    assert emails == {"b@two.dev"}
    assert world.client.get(f"/projects/{pid(a)}/members", headers=_bearer(b)).status_code == 403
