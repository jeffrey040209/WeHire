"""Read old stored AI payloads without weakening current contracts."""
from collections.abc import Mapping
from pydantic import BaseModel, model_validator

class StoredAICompatibility(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def discard_retired_labels(cls, data):
        # Only these obsolete top-level keys are tolerated. Domain classes retain
        # extra="forbid", so all other unexpected fields still fail validation.
        if isinstance(data, Mapping):
            return {key: value for key, value in data.items()
                if key not in {"prompt_version", "schema_version"}}
        return data
