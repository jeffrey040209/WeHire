"""The exact reply shape, written out from each agent's output schema so the prompt and the backend check
never drift apart. Models that skim the long JSON schema still see the outer shape in plain words.
No curly braces in this text: some prompts are rendered as templates."""


def _kind(spec):
    if "anyOf" in spec:
        kinds = [_kind(option) for option in spec["anyOf"]]
        return " or ".join(dict.fromkeys(k for k in kinds if k != "null")) + (" or null" if "null" in kinds else "")
    kind = spec.get("type", "object")
    if isinstance(kind, list):
        return " or ".join(kind)
    if kind == "array":
        return f"array of {_kind(spec['items'])}s" if "items" in spec and "type" in spec["items"] else "array of objects"
    return kind


def keys_line(model, notes=None, omit=()):
    """'name (array of objects): note; ...' for every top-level key of the model in schema order, except legacy
    keys the model should no longer send (omit)."""
    notes = notes or {}
    return "; ".join(f"{name} ({_kind(spec)})" + (f": {notes[name]}" if name in notes else "")
        for name, spec in model.model_json_schema()["properties"].items() if name not in omit)


def reply_shape(model, notes=None, omit=()):
    """One paragraph telling the model the reply's outer shape: a single object with exactly these keys."""
    return ("Reply shape: exactly ONE JSON object and nothing else. Never a JSON array at the top level (not a list "
        "of items, rows, criteria or levels, and not one object per item or level), no code fence, no text before or "
        f"after it. Its top-level keys are: {keys_line(model, notes, omit)}. Include every key. Use an empty array when a "
        "list has nothing to report, null only where null is allowed, and add no other keys.")


def task_reminder(task, model, omit=()):
    """The last line of a long user message: what to write and its outer shape. Placed after the data because a
    model reading 20k tokens of resume and rubric JSON may otherwise answer in the shape of the data it just read
    (job 848 returned the rating list instead of a recommendation)."""
    keys = ", ".join(name for name in model.model_json_schema()["properties"] if name not in omit)
    return (f"Now write {task}. Reply with ONE JSON object, not an array and not a copy of the data above, "
        f"whose top-level keys are: {keys}.")
