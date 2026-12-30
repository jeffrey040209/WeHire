"""Tools → Models: one AI model for the workspace, picked by an admin from the models the endpoint lists."""
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import select

from app.models import AuditEvent
from app.schemas.ai_models import ModelChoice, ModelOptions
from app.services import ai_models as service

from test_auth import ORIGIN, harness  # noqa: E402,F401

SERVED = ["qwen3-32b", "llama-4-scout"]


@pytest.fixture
def models(harness, monkeypatch):
    h = harness
    settings = h.settings.model_copy(update={"llm_api_key": SecretStr("key"), "llm_base_url": "https://llm.example.com/v1", "llm_model": "auto"})
    listed = {"ids": list(SERVED)}
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    monkeypatch.setattr(service, "served_models", lambda s, fresh=False: listed["ids"])
    h.listed = listed
    h.model_settings = settings
    return h


def headers(h, who):
    assert h.login(who=who).status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}


def test_admins_pick_the_model_and_new_jobs_use_it(models):
    h = models
    hr = headers(h, "hr")
    first = h.client.get("/staff/ai-models").json()
    # Nothing picked: LLM_MODEL=auto means the first model the endpoint lists.
    assert first["models"] == SERVED and first["chosen"] is None and first["default"] == "auto"
    assert first["default_model"] == "qwen3-32b" and first["in_use"] == "qwen3-32b" and first["can_change"] is True
    assert service.current(h.db, h.model_settings) == "auto"

    saved = h.client.put("/staff/ai-models", json={"model": "llama-4-scout"}, headers=hr)
    assert saved.status_code == 200
    body = saved.json()
    assert body["chosen"] == "llama-4-scout" and body["in_use"] == "llama-4-scout" and body["changed_by"] and body["changed_at"]
    assert service.current(h.db, h.model_settings) == "llama-4-scout"
    assert h.db.scalar(select(AuditEvent).where(AuditEvent.action == "ai.model_changed")) is not None

    # Only models the endpoint lists can be picked.
    refused = h.client.put("/staff/ai-models", json={"model": "gpt-unknown"}, headers=hr)
    assert refused.status_code == 422 and "doesn't offer" in refused.json()["detail"]

    # A picked model the endpoint stops listing is flagged.
    h.listed["ids"] = ["qwen3-32b"]
    assert h.client.get("/staff/ai-models").json()["chosen_missing"] is True

    # Back to the server setting.
    cleared = h.client.put("/staff/ai-models", json={"model": None}, headers=hr).json()
    assert cleared["chosen"] is None and cleared["in_use"] == "qwen3-32b" and cleared["changed_by"] is None
    assert service.current(h.db, h.model_settings) == "auto"


def test_hiring_managers_see_the_model_but_cannot_change_it(models):
    h = models
    manager = headers(h, "manager")
    seen = h.client.get("/staff/ai-models").json()
    assert seen["can_change"] is False and seen["in_use"] == "qwen3-32b"
    refused = h.client.put("/staff/ai-models", json={"model": "llama-4-scout"}, headers=manager)
    assert refused.status_code == 403 and service.chosen(h.db) is None


def test_the_model_cannot_be_changed_when_the_list_cannot_be_read(models):
    h = models
    hr = headers(h, "hr")
    h.listed["ids"] = None
    seen = h.client.get("/staff/ai-models").json()
    assert seen["models"] is None and seen["in_use"] is None
    assert h.client.put("/staff/ai-models", json={"model": "qwen3-32b"}, headers=hr).status_code == 503


def test_each_model_keeps_its_own_settings_and_new_jobs_use_them(models):
    h = models
    hr = headers(h, "hr")
    url = "/staff/ai-models/options"
    base = h.model_settings
    defaults = h.client.get("/staff/ai-models").json()["defaults"]
    assert defaults == {"temperature": base.llm_temperature, "max_tokens": base.llm_max_tokens}

    saved = h.client.put(url, json={"model": "llama-4-scout", "temperature": 0.7, "max_tokens": 4000}, headers=hr)
    assert saved.status_code == 200 and saved.json()["options"] == {"llama-4-scout": {"temperature": 0.7, "max_tokens": 4000}}
    assert h.client.put(url, json={"model": "qwen3-32b", "temperature": 0.3}, headers=hr).status_code == 200

    # Following auto: the settings of the model it resolves to (the first listed, qwen3-32b).
    following = service.applied(h.db, base)
    assert following.llm_model == "auto" and following.llm_temperature == 0.3 and following.llm_max_tokens == base.llm_max_tokens
    # Pinned: that model's settings.
    assert h.client.put("/staff/ai-models", json={"model": "llama-4-scout"}, headers=hr).json()["options"]["llama-4-scout"]["max_tokens"] == 4000
    pinned = service.applied(h.db, base)
    assert (pinned.llm_model, pinned.llm_temperature, pinned.llm_max_tokens) == ("llama-4-scout", 0.7, 4000)

    # Both empty goes back to the server defaults, and the picked model stays picked.
    reset = h.client.put(url, json={"model": "llama-4-scout"}, headers=hr).json()
    assert "llama-4-scout" not in reset["options"] and reset["chosen"] == "llama-4-scout"
    assert service.applied(h.db, base).llm_temperature == base.llm_temperature
    assert h.client.put(url, json={"model": "gpt-unknown", "temperature": 0.5}, headers=hr).status_code == 422

    manager = headers(h, "manager")
    assert h.client.put(url, json={"model": "qwen3-32b", "temperature": 0.9}, headers=manager).status_code == 403
    assert service.options(h.db)["qwen3-32b"] == {"temperature": 0.3}


def test_choice_shape():
    assert ModelChoice.model_validate({"model": "  qwen3-32b "}).model == "qwen3-32b"
    assert ModelChoice.model_validate({"model": None}).model is None
    for bad in [{"model": ""}, {"model": "x" * 101}, {}, {"model": "a", "extra": 1}]:
        with pytest.raises(ValidationError):
            ModelChoice.model_validate(bad)
    ModelOptions.model_validate({"model": "a", "temperature": 1.99, "max_tokens": 32768})
    for bad in [{"model": "a", "temperature": 2}, {"model": "a", "temperature": -0.1}, {"model": "a", "max_tokens": 0},
                {"model": "a", "max_tokens": 40000}, {"model": "a", "max_tokens": "100"}]:
        with pytest.raises(ValidationError):
            ModelOptions.model_validate(bad)
