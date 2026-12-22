"""The configured endpoint's model list (GET /models) is read only for LLM_MODEL=auto or after the endpoint refused the
configured model, which is then swapped for the model it lists. Mock transports only, no real calls."""
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from app.agents import model_client
from app.agents.model_client import AlibabaProvider, ProviderError
from app.core.config import Settings

BASE = "https://llm.example.test:8443"


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch):
    monkeypatch.setattr(model_client, "_SERVED", {})
    monkeypatch.setattr(model_client, "_CHECKED", set())


def provider(respond, model="Configured-Model"):
    settings = Settings(_env_file=None, llm_api_key="synthetic-key", llm_base_url=BASE, llm_model=model, llm_extra_body="{}")
    snapshot = SimpleNamespace(model=model, base_url=BASE, temperature=0.1, max_tokens=100, timeout_seconds=10)
    return AlibabaProvider(settings, transport=httpx.MockTransport(respond)), snapshot


def context():
    return SimpleNamespace(check=lambda: None, deadline=time.monotonic() + 60)


def chat(content='{"ok": true}'):
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]})


def server(models, *, refuse_unlisted=True, seen=None):
    """A self-hosted endpoint serving `models`; it refuses any other model with 403, like a LiteLLM proxy."""
    def respond(request):
        if request.method == "GET":
            (seen if seen is not None else []).append("GET /models")
            assert request.url.path == "/models" and request.headers["authorization"] == "Bearer synthetic-key"
            return httpx.Response(200, json={"object": "list", "data": [{"id": m, "object": "model"} for m in models]})
        name = json.loads(request.content)["model"]
        (seen if seen is not None else []).append(name)
        return httpx.Response(403, json={"error": "key not allowed"}) if refuse_unlisted and name not in models else chat()
    return respond


def test_a_served_model_sends_one_request_and_never_reads_the_list():
    seen = []
    p, snapshot = provider(server(["Configured-Model"], seen=seen))
    assert json.loads(p.generate(snapshot, [{"role": "user", "content": "x"}], context())) == {"ok": True}
    assert seen == ["Configured-Model"]


def test_an_unserved_model_is_swapped_for_the_one_the_server_lists():
    seen = []
    p, snapshot = provider(server(["Muse-Glimmer-1.5"], seen=seen))
    assert json.loads(p.generate(snapshot, [{"role": "user", "content": "x"}], context())) == {"ok": True}
    assert seen == ["Configured-Model", "GET /models", "Muse-Glimmer-1.5"]
    # Remembered: the next request goes straight to the listed model, reading the cached list.
    seen.clear()
    p.generate(snapshot, [{"role": "user", "content": "x"}], context())
    assert seen == ["Muse-Glimmer-1.5"]


def test_several_other_models_are_not_guessed_between():
    p, snapshot = provider(server(["Model-A", "Model-B"]))
    with pytest.raises(ProviderError) as error:
        p.generate(snapshot, [{"role": "user", "content": "x"}], context())
    assert (error.value.code, error.value.detail, error.value.retry) == ("provider_configuration", "model_not_served", False)


def test_a_refusal_with_an_unreadable_list_stays_a_configuration_error():
    p, snapshot = provider(lambda request: httpx.Response(403, json={"error": "forbidden"}))
    with pytest.raises(ProviderError) as error:
        p.generate(snapshot, [{"role": "user", "content": "x"}], context())
    assert (error.value.code, error.value.detail) == ("provider_configuration", "http_403")


def test_a_refused_key_for_a_listed_model_is_not_swapped():
    p, snapshot = provider(lambda request: httpx.Response(200, json={"data": [{"id": "Configured-Model"}]})
        if request.method == "GET" else httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(ProviderError) as error:
        p.generate(snapshot, [{"role": "user", "content": "x"}], context())
    assert (error.value.code, error.value.detail) == ("provider_configuration", "http_401")


def test_auto_uses_the_listed_model_from_the_first_request():
    seen = []
    p, snapshot = provider(server(["Muse-Glimmer-1.5", "Other"], seen=seen), model="auto")
    p.generate(snapshot, [{"role": "user", "content": "x"}], context())
    assert seen == ["GET /models", "Muse-Glimmer-1.5"]


def test_auto_without_a_readable_list_is_a_configuration_error():
    p, snapshot = provider(lambda request: httpx.Response(404), model="auto")
    with pytest.raises(ProviderError) as error:
        p.generate(snapshot, [{"role": "user", "content": "x"}], context())
    assert (error.value.code, error.value.detail) == ("provider_configuration", "model_not_served")
