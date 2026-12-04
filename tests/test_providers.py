"""Bring-your-own provider and API key: stored encrypted, never leaked, used per company."""
import pytest
from sqlalchemy import text

import app.rag.llm as real_llm
from app import crypto
from app.config import settings
from app.db import OwnerSessionLocal
from tests.test_query import ACME_PTO, fake_llm, kb  # noqa: F401  (fixtures)

SECRET = "sk-test-SECRETVALUE-9876"


def _url(world, name="Acme", suffix=""):
    return f"/projects/{world.ids[name]}/settings{suffix}"


def _put(world, who="alice", name="Acme", **body):
    return world.client.put(_url(world, name), json=body, headers=world.headers(who))


def test_default_is_platform_claude_without_own_key(world):
    body = world.client.get(_url(world), headers=world.headers("alice")).json()
    assert body["provider"] == "default" and body["has_own_key"] is False
    assert {p["id"] for p in body["providers"]} == {"anthropic", "openai", "gemini"}


def test_admin_saves_own_provider_key_and_it_is_never_returned(world):
    r = _put(world, provider="openai", llm_model="gpt-4o-mini", api_key=SECRET)
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "openai" and body["has_own_key"] is True
    assert body["key_hint"] == "…9876"
    assert SECRET not in r.text
    again = world.client.get(_url(world), headers=world.headers("alice"))
    assert SECRET not in again.text and "SECRETVALUE" not in again.text


def test_key_is_encrypted_in_the_database(world):
    _put(world, provider="gemini", llm_model="gemini-2.0-flash", api_key=SECRET)
    with OwnerSessionLocal() as db:
        stored = db.execute(text("SELECT llm_api_key_encrypted FROM projects WHERE name='Acme'")
                            ).scalar_one()
    assert SECRET not in stored and "SECRETVALUE" not in stored
    assert crypto.decrypt(stored) == SECRET


def test_keeping_saved_key_when_only_changing_model(world):
    _put(world, provider="openai", llm_model="gpt-4o", api_key=SECRET)
    r = _put(world, provider="openai", llm_model="gpt-4o-mini")  # no api_key: keep it
    assert r.status_code == 200 and r.json()["key_hint"] == "…9876"
    # But a different provider cannot reuse the key saved for another one.
    assert _put(world, provider="gemini", llm_model="gemini-2.0-flash").status_code == 422


def test_validation_does_not_echo_the_key(world):
    r = _put(world, provider="openai", llm_model="gpt-4o", api_key="short")
    assert r.status_code == 422 and "short" not in r.text.replace("does not look like", "")
    assert _put(world, provider="nope", llm_model="x", api_key=SECRET).status_code == 422
    assert _put(world, provider="openai", llm_model="bad model!", api_key=SECRET).status_code == 422
    assert _put(world, provider="openai", llm_model="gpt-4o").status_code == 422  # no key at all


def test_switching_back_to_default_deletes_the_key(world):
    _put(world, provider="openai", llm_model="gpt-4o", api_key=SECRET)
    r = _put(world, provider="default", llm_model="claude-sonnet-5-5")
    assert r.status_code == 200 and r.json()["has_own_key"] is False
    with OwnerSessionLocal() as db:
        assert db.execute(text("SELECT llm_api_key_encrypted FROM projects WHERE name='Acme'")
                          ).scalar_one() is None


def test_default_provider_still_restricted_to_allowlist(world):
    assert _put(world, provider="default", llm_model="gpt-4o").status_code == 422


def test_only_own_admin_can_read_or_change_provider(world):
    body = {"provider": "openai", "llm_model": "gpt-4o", "api_key": SECRET}
    for who in ("bob", "gina"):
        h = world.headers(who)
        assert world.client.get(_url(world), headers=h).status_code == 403
        assert world.client.put(_url(world), json=body, headers=h).status_code == 403
        assert world.client.post(_url(world, suffix="/test"), json=body,
                                 headers=h).status_code == 403


def test_query_uses_the_companys_own_provider_and_key(kb, monkeypatch):  # noqa: F811
    world = kb
    _put(world, provider="openai", llm_model="gpt-4o-mini", api_key=SECRET)
    seen = []

    def fake(system, user, model=None, provider=None, api_key=None):
        seen.append((model, provider, api_key))
        return "According to the documents: [1]"

    monkeypatch.setattr(real_llm, "generate", fake)
    ask = world.client.post(f"/projects/{world.ids['Acme']}/query",
                            json={"question": ACME_PTO}, headers=world.headers("bob"))
    assert ask.status_code == 200
    assert seen == [("gpt-4o-mini", "openai", SECRET)]
    # Globex never configured anything: it must NOT receive Acme's key.
    seen.clear()
    world.client.post(f"/projects/{world.ids['Globex']}/query",
                      json={"question": "Employees get 18 days of paid time off per year."},
                      headers=world.headers("gina"))
    assert seen and seen[0][1:] == (None, None)


def test_unreadable_stored_key_gives_clear_503(kb, monkeypatch):  # noqa: F811
    world = kb
    _put(world, provider="openai", llm_model="gpt-4o", api_key=SECRET)
    monkeypatch.setattr(settings, "encryption_key",
                        "ZmFrZWZha2VmYWtlZmFrZWZha2VmYWtlZmFrZWZha2U=")
    ask = world.client.post(f"/projects/{world.ids['Acme']}/query",
                            json={"question": ACME_PTO}, headers=world.headers("bob"))
    assert ask.status_code == 503 and "re-enter" in ask.json()["detail"]
    assert SECRET not in ask.text


def test_test_connection_reports_ok_and_failure_without_saving(world, monkeypatch):
    calls = []

    def fake(system, user, model=None, provider=None, api_key=None):
        calls.append((provider, api_key))
        if api_key == "bad-key-00000":
            raise real_llm.LLMUnavailable("LLM request failed: AuthenticationError")
        return "OK"

    monkeypatch.setattr(real_llm, "generate", fake)
    h = world.headers("alice")
    ok = world.client.post(_url(world, suffix="/test"), headers=h, json={
        "provider": "openai", "llm_model": "gpt-4o", "api_key": SECRET})
    assert ok.json() == {"ok": True, "message": "Connection works."}
    bad = world.client.post(_url(world, suffix="/test"), headers=h, json={
        "provider": "openai", "llm_model": "gpt-4o", "api_key": "bad-key-00000"})
    assert bad.json()["ok"] is False and "AuthenticationError" in bad.json()["message"]
    assert "bad-key-00000" not in bad.text
    # Nothing was saved by testing.
    assert world.client.get(_url(world), headers=h).json()["has_own_key"] is False


@pytest.mark.parametrize("provider,model,base_url,token_arg", [
    ("openai", "gpt-4o", None, "max_completion_tokens"),
    ("gemini", "gemini-2.0-flash", real_llm.GEMINI_BASE_URL, "max_tokens"),
])
def test_generate_routes_to_openai_compatible_endpoints(monkeypatch, provider, model,
                                                         base_url, token_arg):
    seen = {}

    class Completions:
        def create(self, **kw):
            seen["create"] = kw
            msg = type("M", (), {"content": " hello "})()
            return type("R", (), {"choices": [type("C", (), {"message": msg})()]})()

    class FakeOpenAI:
        def __init__(self, **kw):
            seen["init"] = kw
            self.chat = type("Chat", (), {"completions": Completions()})()

    monkeypatch.setattr(real_llm, "OpenAI", FakeOpenAI)
    out = real_llm.generate("sys", "usr", model=model, provider=provider, api_key="k-12345678")
    assert out == "hello"
    assert seen["init"]["api_key"] == "k-12345678"
    assert seen["init"].get("base_url") == base_url
    assert seen["create"]["model"] == model and token_arg in seen["create"]
    assert seen["create"]["messages"][0] == {"role": "system", "content": "sys"}


def test_provider_failure_message_never_contains_the_key(monkeypatch):
    class Boom:
        def __init__(self, **kw):
            raise RuntimeError(f"bad key {kw['api_key']}")

    monkeypatch.setattr(real_llm, "OpenAI", Boom)
    with pytest.raises(real_llm.LLMUnavailable) as e:
        real_llm.generate("s", "u", model="gpt-4o", provider="openai", api_key=SECRET)
    assert SECRET not in str(e.value) and "RuntimeError" in str(e.value)
