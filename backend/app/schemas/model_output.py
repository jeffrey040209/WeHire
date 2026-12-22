"""Tolerant reading of model replies.

A reply is repaired only where the repair cannot add or change a fact: an object wrapped in a one-item array, a
Markdown fence or a chat message is unwrapped, an extra key is ignored, an id written as "359" is read as 359, a rating between half
steps is rounded down, an over-long text is shortened and a label's case or spacing is normalised. Whatever the
reply claims about the resume is still checked by each agent's own validation afterwards.
"""
import json
import math
import re

from pydantic import BeforeValidator, ConfigDict

# For model output only: an extra key the model added is dropped instead of failing the reply. The JSON schema shown
# to the model still says no other keys.
MODEL_REPLY = ConfigDict(extra="ignore", str_strip_whitespace=True, json_schema_extra={"additionalProperties": False})

_FENCE = re.compile(r"^```[A-Za-z]*\s*(.*?)\s*```$", re.S)


def _message_content(data):
    """The answer text when the reply is a chat message, {"role": "assistant", "content": "<the JSON answer>"}."""
    if isinstance(data, dict) and "role" in data and set(data) <= {"role", "content", "name"} and isinstance(data.get("content"), str):
        return data["content"]
    return None


def object_reply(raw):
    """The JSON object a model was asked for, when it came wrapped in a one-item array, a Markdown code fence or a
    chat message whose content is the JSON answer (qwen4-max, job 876). Anything else is returned unchanged, for
    the caller's validation to judge."""
    if not isinstance(raw, str):
        return raw
    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except ValueError:
        return raw
    item = data[0] if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict) else data
    content = _message_content(item)
    if content is not None:
        inner = object_reply(content)
        try:
            json.loads(inner)
        except (TypeError, ValueError):
            return raw
        return inner
    if item is not data:
        return json.dumps(item)
    return text if fenced else raw


def list_reply(raw, key, marker, **defaults):
    """A reply that is only the main list (e.g. the questions themselves) is the whole answer: read it as
    {key: [...], **defaults}. Applies only when every item carries the marker field, so nothing is guessed; a single
    item may already have been unwrapped from its one-item array by object_reply."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return raw
    if isinstance(data, dict) and marker in data and key not in data:
        data = [data]
    if isinstance(data, list) and data and all(isinstance(item, dict) and marker in item for item in data):
        return json.dumps({key: data, **defaults})
    return raw


def whole_number(value):
    """An id written as a numeric string is read as the number; anything else is left to validation."""
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return value


ModelId = BeforeValidator(whole_number)


def half_step(value):
    """A 0-4 rating written as a string or between half steps (3.25) is read as the half step below it, never above."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return value
    if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 4 and (value * 2) % 1:
        return math.floor(value * 2) / 2
    return value


def clip(limit):
    """Shorten a text longer than the limit, ending it with an ellipsis, instead of failing the reply."""
    def cut(value):
        if isinstance(value, str) and len(value.strip()) > limit:
            return value.strip()[: limit - 1].rstrip() + "…"
        return value
    return BeforeValidator(cut)


def label(value):
    """'Priority Review' or 'priority-review' read as 'priority_review'."""
    if isinstance(value, str):
        return re.sub(r"[\s\-]+", "_", value.strip().lower())
    return value


_UNSAFE = re.compile(r"\s*(?:https?://\S+|www\.\S+|<[^>]+>|\b\d+(?:\.\d+)?\s*%)", re.I)


def scrub(model):
    """The same reply with links, HTML tags and percentages removed from every text, instead of failing it for
    them. Returns the original model when there is nothing to remove; the result is validated again."""
    def clean(value):
        if isinstance(value, str):
            return re.sub(r"\s{2,}", " ", _UNSAFE.sub("", value)).strip()
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()}
        return value
    data = model.model_dump(mode="json")
    cleaned = clean(data)
    return model if cleaned == data else type(model).model_validate(cleaned)
