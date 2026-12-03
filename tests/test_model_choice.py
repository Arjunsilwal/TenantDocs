"""Each company's admin chooses which Claude model answers its questions."""
import pytest

from app.config import settings
from tests.test_query import ACME_PTO, fake_llm, kb  # noqa: F401  (fixtures)


def _settings_url(world, name="Acme"):
    return f"/projects/{world.ids[name]}/settings"


def test_default_is_server_model(world):
    r = world.client.get(_settings_url(world), headers=world.headers("alice"))
    assert r.status_code == 200
    body = r.json()
    assert body["llm_model"] == settings.llm_model and body["is_default"] is True
    assert "claude-haiku-5-5" in {m["id"] for m in body["available_models"]}


def test_admin_changes_model_and_it_is_used_for_answers(kb, fake_llm):  # noqa: F811
    world = kb
    alice = world.headers("alice")
    r = world.client.put(_settings_url(world), json={"llm_model": "claude-haiku-5-5"},
                         headers=alice)
    assert r.status_code == 200 and r.json()["llm_model"] == "claude-haiku-5-5"
    ask = world.client.post(f"/projects/{world.ids['Acme']}/query",
                            json={"question": ACME_PTO}, headers=world.headers("bob"))
    assert ask.status_code == 200
    assert fake_llm.models[-1] == "claude-haiku-5-5"


def test_unknown_model_rejected(world):
    r = world.client.put(_settings_url(world), json={"llm_model": "gpt-4"},
                         headers=world.headers("alice"))
    assert r.status_code == 422


def test_standard_user_and_other_company_admin_cannot_read_or_change(world):
    url = _settings_url(world)
    for who in ("bob", "gina"):
        h = world.headers(who)
        assert world.client.get(url, headers=h).status_code == 403
        assert world.client.put(url, json={"llm_model": "claude-haiku-5-5"},
                                headers=h).status_code == 403
    assert world.client.get(url).status_code == 401


def test_companies_keep_independent_models(world):
    world.client.put(_settings_url(world), json={"llm_model": "claude-opus-5-5"},
                     headers=world.headers("alice"))
    globex = world.client.get(_settings_url(world, "Globex"), headers=world.headers("gina"))
    assert globex.json()["is_default"] is True
    acme = world.client.get(_settings_url(world), headers=world.headers("alice"))
    assert acme.json()["llm_model"] == "claude-opus-5-5"


@pytest.mark.parametrize("model", [None, "claude-sonnet-5-5"])
def test_generate_uses_given_model_else_default(monkeypatch, model):
    import app.rag.llm as real

    seen = {}

    class Msg:
        content = []

    class Client:
        def __init__(self, **kw):
            self.messages = self

        def create(self, **kw):
            seen.update(kw)
            return Msg()

    monkeypatch.setattr(settings, "anthropic_api_key", "k")
    monkeypatch.setattr(real, "Anthropic", Client)
    real.generate("s", "u", model=model)
    assert seen["model"] == (model or settings.llm_model)
