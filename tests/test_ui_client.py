"""The UI's only way in is ApiClient, so test it against the real app (TestClient is an
httpx.Client)."""
import pytest

from app.rag import llm
from tests.test_query import FakeLLM
from ui.api_client import ApiClient, ApiError

PASSWORD = "s3cret-pass!"


@pytest.fixture
def api(world):
    def make(user: str | None = None) -> ApiClient:
        c = ApiClient(world.client)
        if user:
            c.login(f"{user}@test.dev", PASSWORD)
        return c

    return make


def test_login_and_me_lists_projects_with_roles(api):
    me = api("alice").me()
    assert me["email"] == "alice@test.dev"
    assert [(p["name"], p["role"]) for p in me["projects"]] == [("Acme", "admin")]


def test_wrong_password_raises_401(api):
    with pytest.raises(ApiError) as e:
        api().login("alice@test.dev", "wrong")
    assert e.value.status == 401


def test_validation_errors_become_readable_text(api, world):
    with pytest.raises(ApiError) as e:
        api("alice").query(world.ids["Acme"], "")
    assert e.value.status == 422 and e.value.detail


def test_admin_document_lifecycle(api, world):
    admin, pid = api("alice"), world.ids["Acme"]
    doc = admin.upload_document(pid, "notes.txt", b"Employees get 25 days of paid time off.")
    assert doc["filename"] == "notes.txt"
    listed = admin.list_documents(pid)
    assert [d["status"] for d in listed] == ["ready"]
    admin.delete_document(pid, doc["id"])
    assert admin.list_documents(pid) == []


def test_member_cannot_manage_documents_but_error_is_clear(api, world):
    member, pid = api("bob"), world.ids["Acme"]
    for call in (lambda: member.list_documents(pid),
                 lambda: member.upload_document(pid, "a.txt", b"x")):
        with pytest.raises(ApiError) as e:
            call()
        assert e.value.status == 403


def test_two_clients_are_isolated_from_each_other(api, world, monkeypatch):
    """Two 'browser windows': each client only ever sees its own tenant."""
    monkeypatch.setattr(llm, "generate", FakeLLM())
    acme, globex = api("alice"), api("gina")
    acme.upload_document(world.ids["Acme"], "a.txt", b"Acme text")
    globex.upload_document(world.ids["Globex"], "g.txt", b"Globex text")
    assert [d["filename"] for d in acme.list_documents(world.ids["Acme"])] == ["a.txt"]
    with pytest.raises(ApiError) as e:
        acme.list_documents(world.ids["Globex"])
    assert e.value.status == 403
    with pytest.raises(ApiError) as e:
        globex.query(world.ids["Acme"], "anything")
    assert e.value.status == 403


def test_unreachable_api_is_reported_not_crashed():
    import httpx

    client = ApiClient(httpx.Client(base_url="http://127.0.0.1:9", timeout=1))
    with pytest.raises(ApiError) as e:
        client.me()
    assert e.value.status == 0 and "Cannot reach" in e.value.detail


def test_signup_then_create_user_then_new_user_logs_in(api, world):
    admin = api()
    admin.signup("boss@corp.dev", "long-enough-pw", "Corp")
    pid = admin.me()["projects"][0]["project_id"]
    admin.create_user(pid, "staff@corp.dev", "staff-password")
    assert {m["email"] for m in admin.list_members(pid)} == {"boss@corp.dev", "staff@corp.dev"}

    staff = api()
    staff.login("staff@corp.dev", "staff-password")
    assert staff.me()["projects"][0]["role"] == "member"
    with pytest.raises(ApiError) as e:
        staff.create_user(pid, "x@corp.dev", "long-enough-pw")
    assert e.value.status == 403


def test_admin_can_switch_model_through_client(api, world):
    admin = api("alice")
    pid = world.ids["Acme"]
    assert admin.get_settings(pid)["is_default"] is True
    assert admin.set_model(pid, "claude-haiku-5-5")["llm_model"] == "claude-haiku-5-5"
    with pytest.raises(ApiError) as e:
        api("bob").set_model(pid, "claude-haiku-5-5")
    assert e.value.status == 403


def test_client_saves_own_provider_and_tests_connection(api, world, monkeypatch):
    from app.rag import llm as real

    monkeypatch.setattr(real, "generate", lambda *a, **k: "OK")
    admin, pid = api("alice"), world.ids["Acme"]
    assert admin.test_settings(pid, "openai", "gpt-4o", "sk-abcdefgh1234")["ok"] is True
    saved = admin.update_settings(pid, "openai", "gpt-4o", "sk-abcdefgh1234")
    assert saved["provider"] == "openai" and saved["key_hint"] == "…1234"
    assert "sk-abcdefgh1234" not in str(saved)
