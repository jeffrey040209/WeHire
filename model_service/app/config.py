from pathlib import Path
from typing import Literal
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    local_model_api_key: SecretStr = Field(min_length=32)
    embedding_model: str = "Qwen/Qwen3-Embedding-0.6B"
    embedding_dimensions: int = Field(default=1024, ge=32, le=1024)
    rerank_model: str = "Qwen/Qwen3-Reranker-0.6B"
    local_model_device: Literal["auto", "cpu", "mps"] = "auto"
    local_model_batch_size: int = Field(default=2, ge=1, le=8)
    local_model_max_tokens: int = Field(default=2048, ge=128, le=8192)
    # The model runs one request at a time. Others wait this long for their turn, then get "busy" (503).
    # Keep it under the backend's LOCAL_MODEL_TIMEOUT_SECONDS (90), which includes this wait.
    local_model_queue_seconds: float = Field(default=60, ge=0, le=120)
    local_model_query_instruction: str = "Retrieve project passages relevant to the supplied hiring role or question."
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore", hide_input_in_errors=True,
    )
