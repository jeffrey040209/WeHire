"""The AI model every AI feature uses, chosen by an admin on the Models page (Tools), and each model's settings.

One choice for the whole workspace, stored in app_settings under "ai.model" as
{"model": <id or null>, "options": {<model id>: {"temperature": <float>, "max_tokens": <int>}}}.
AI jobs read it when they are queued (applied), so a change applies to the next job; queued and running jobs keep what
they were queued with. With no model picked, LLM_MODEL from the server settings applies ("auto" = the first model the
endpoint lists), with the settings saved for the model it resolves to. A model without saved settings uses
LLM_TEMPERATURE and LLM_MAX_TOKENS. Features that ask for shorter replies keep their own lower token caps.
"""
from sqlalchemy import select

from app.agents.model_client import choose_model, configured, served_models
from app.core.config import get_settings
from app.models import AppSetting, User
from app.services import audit

KEY = "ai.model"
MAX_SAVED = 100


class ModelChoiceError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail
        super().__init__(detail)


def _setting(db):
    return db.scalar(select(AppSetting).where(AppSetting.key == KEY))


def _value(setting):
    return setting.value if setting and isinstance(setting.value, dict) else {}


def chosen(db):
    """The model an admin picked, or None to follow the server settings."""
    model = _value(_setting(db)).get("model")
    return model if isinstance(model, str) and model else None


def options(db):
    """Saved settings per model id; values outside the allowed ranges are ignored."""
    saved = _value(_setting(db)).get("options")
    result = {}
    for model, entry in (saved.items() if isinstance(saved, dict) else []):
        if not isinstance(entry, dict):
            continue
        clean = {}
        t, m = entry.get("temperature"), entry.get("max_tokens")
        if isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t < 2:
            clean["temperature"] = float(t)
        if isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 32768:
            clean["max_tokens"] = m
        if clean:
            result[model] = clean
    return result


def current(db, settings=None):
    """The model to record on a new AI job."""
    return chosen(db) or (settings or get_settings()).llm_model


def applied(db, settings):
    """The server settings with the workspace's model and that model's settings, for queuing one AI job."""
    model = current(db, settings)
    saved = options(db)
    target = model
    if model == "auto" and saved:
        # The saved settings belong to the model "auto" resolves to; the endpoint's list is cached for five minutes.
        served = served_models(settings) if configured(settings) else None
        target = choose_model(model, served) if served else None
    entry = saved.get(target, {}) if target else {}
    return settings.model_copy(update={"llm_model": model,
        "llm_temperature": entry.get("temperature", settings.llm_temperature),
        "llm_max_tokens": entry.get("max_tokens", settings.llm_max_tokens)})


def _name(user):
    name = " ".join(p for p in (user.first_name, user.last_name) if p)
    return name or user.email.split("@")[0].replace(".", " ").title()


def view(db, auth, *, fresh=False):
    settings = get_settings()
    ready = configured(settings)
    served = served_models(settings, fresh=fresh) if ready else None
    choice = chosen(db)
    default = settings.llm_model
    # What the server setting means right now: "auto" (or a model the endpoint doesn't list) becomes the listed one.
    default_model = choose_model(default, served) if served else (None if default == "auto" else default)
    setting = _setting(db)
    who = db.get(User, setting.updated_by_id) if setting and choice and setting.updated_by_id else None
    return {
        "configured": ready, "models": served, "chosen": choice, "default": default, "default_model": default_model,
        "in_use": choice or default_model,
        # A picked model the endpoint stopped listing: new AI work would fail until another is picked.
        "chosen_missing": bool(choice and served and choice not in served),
        "options": options(db),
        "defaults": {"temperature": settings.llm_temperature, "max_tokens": settings.llm_max_tokens},
        "can_change": auth.is_admin,
        "changed_by": _name(who) if who else None,
        "changed_at": setting.updated_at if setting and choice else None,
    }


def _store(db, auth, value):
    setting = _setting(db)
    if setting is None:
        db.add(AppSetting(key=KEY, value=value, updated_by_id=auth.user.id))
    else:
        setting.value, setting.updated_by_id = value, auth.user.id


def _offered(model):
    settings = get_settings()
    served = served_models(settings, fresh=True) if configured(settings) else None
    if served is None:
        raise ModelChoiceError(503, "The AI endpoint's model list couldn't be read, so models can't be changed right now. Try again shortly.")
    if model not in served:
        raise ModelChoiceError(422, "The AI endpoint doesn't offer that model. Refresh the list and pick again.")


def _admin(auth):
    if not auth.is_admin:
        raise ModelChoiceError(403, "Only admins can change AI models.")


def save(db, auth, model):
    _admin(auth)
    if model is not None:
        _offered(model)
    _store(db, auth, {**_value(_setting(db)), "model": model})
    audit.record(db, "ai.model_changed", actor_id=auth.user.id)
    db.commit()
    return view(db, auth)


def save_options(db, auth, model, temperature, max_tokens):
    """Save one model's settings; leaving both empty goes back to the server defaults."""
    _admin(auth)
    saved = options(db)
    if temperature is None and max_tokens is None:
        saved.pop(model, None)
    else:
        _offered(model)
        if model not in saved and len(saved) >= MAX_SAVED:
            raise ModelChoiceError(422, "Too many models have their own settings. Reset some to the defaults first.")
        saved[model] = {k: v for k, v in {"temperature": temperature, "max_tokens": max_tokens}.items() if v is not None}
    _store(db, auth, {**_value(_setting(db)), "options": saved})
    audit.record(db, "ai.model_settings_changed", actor_id=auth.user.id)
    db.commit()
    return view(db, auth)
