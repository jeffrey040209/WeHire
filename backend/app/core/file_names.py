"""Names for uploaded files that would repeat a name already in use."""
MAX_NAME = 255  # the original_filename columns


def numbered(name, taken):
    """The name a new file is saved under: as uploaded, or with " (1)", " (2)"… before its extension when the
    name is already taken (letter case ignored), like a file manager does."""
    used = {t.casefold() for t in taken}
    if name.casefold() not in used:
        return name
    stem, dot, extension = name.rpartition(".")
    if not dot or not stem:
        stem, extension = name, ""
    extension = f".{extension}" if extension else ""
    n = 1
    while True:
        suffix = f" ({n}){extension}"
        candidate = stem[:MAX_NAME - len(suffix)] + suffix
        if candidate.casefold() not in used:
            return candidate
        n += 1
