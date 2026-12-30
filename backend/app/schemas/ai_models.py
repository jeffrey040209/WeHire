"""The workspace's AI model choice (Tools → Models)."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class ModelChoice(BaseModel):
    """The model to use, as the AI endpoint lists it; null follows the server settings (LLM_MODEL)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None


class ModelOptions(BaseModel):
    """One model's settings. Leave a value empty to use the server default; both empty resets the model."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    temperature: Annotated[float, Field(ge=0, lt=2, allow_inf_nan=False)] | None = None
    max_tokens: Annotated[int, Field(ge=1, le=32768, strict=True)] | None = None
