from functools import lru_cache
import ipaddress
import json
import re
from typing import Literal
from pathlib import Path

from pydantic import Field, SecretStr, model_validator, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Request fields the application owns; LLM_EXTRA_BODY may add provider options but never replace these.
LLM_CORE_BODY_FIELDS = frozenset({"model", "messages", "max_tokens", "temperature", "tools", "tool_choice",
    "response_format", "stream", "stream_options", "n"})


class Settings(BaseSettings):
    app_name: str = "WeHire API"
    database_url: SecretStr | None = None
    # Compose overrides networking only; credentials remain in the existing secret URL.
    database_host: str | None = Field(default=None, min_length=1, max_length=253)
    database_port: int | None = Field(default=None, ge=1, le=65535)
    cors_origins: list[str] = ["http://localhost:3012"]
    # Direct peers (IP, CIDR or hostname such as the Compose "frontend" service) whose
    # CF-Connecting-IP / X-Forwarded-For headers identify the real client for rate limits.
    # Empty: forwarded headers are ignored and the socket peer address is used.
    trusted_proxies: list[str] = Field(default_factory=list, max_length=20)

    bootstrap_token: SecretStr | None = None
    # First HR administrator for scripts.seed_admin (from the secret manager); unused once an administrator exists.
    seed_admin_email: str | None = None
    seed_admin_password: SecretStr | None = None

    auth_cookie_secure: bool = True
    auth_session_seconds: int = Field(default=28800, ge=300, le=604800)
    auth_login_window_seconds: int = Field(default=300, ge=30, le=3600)
    auth_login_account_limit: int = Field(default=5, ge=1, le=100)
    auth_login_ip_limit: int = Field(default=30, ge=1, le=1000)

    auth_register_window_seconds: int = Field(default=3600, ge=60, le=86400)
    auth_register_email_limit: int = Field(default=3, ge=1, le=100)
    auth_register_ip_limit: int = Field(default=10, ge=1, le=1000)

    resume_max_bytes: int = Field(default=10485760, ge=1024, le=26214400)
    resume_docx_max_uncompressed_bytes: int = Field(default=20971520, ge=1024, le=52428800)
    resume_text_max_chars: int = Field(default=200000, ge=1000, le=1000000)
    resume_max_pages: int = Field(default=200, ge=1, le=500)
    resume_validation_timeout_seconds: int = Field(default=10, ge=6, le=30)

    resume_vision_enabled: bool = False
    resume_ocr_max_pages: int = Field(default=5, ge=1, le=20)

    # Any OpenAI-compatible chat-completions provider (Alibaba Model Studio, OpenAI, vLLM, ...).
    # LLM_BASE_URL is the https base that /chat/completions is appended to.
    llm_api_key: SecretStr | None = None
    llm_base_url: str = Field(default="https://dashscope-intl.aliyuncs.com/compatible-mode/v1", min_length=1, max_length=500)
    # Provider-specific JSON object merged into every request body (blank = Alibaba's
    # {"enable_thinking": false}; "{}" sends nothing extra). Core request fields cannot be overridden.
    llm_extra_body: str = Field(default="", max_length=2000)
    # Legacy names, used only when LLM_API_KEY / LLM_BASE_URL are not set.
    dashscope_api_key: SecretStr | None = None
    dashscope_base_url: str | None = None
    # "auto" uses the model the endpoint lists (GET /models); see model_client.resolve_model.
    llm_model: str = Field(default="deepseek-v4.1-flash", min_length=1, max_length=100)
    llm_temperature: float = Field(default=0.1, ge=0, lt=2, allow_inf_nan=False)
    llm_max_tokens: int = Field(default=8000, ge=1, le=32768)
    # Per AI request, for every agent. Self-hosted models may need more than hosted APIs (up to 300s).
    # A request is still cut off when its job reaches JOB_MAX_RUNTIME_SECONDS, so raise that too.
    scorecard_timeout_seconds: int = Field(default=45, ge=1, le=300)

    tavily_api_key: SecretStr | None = None
    tavily_monthly_search_limit: int = Field(default=1000, ge=0, le=1000)
    tavily_timeout_seconds: int = Field(default=20, ge=1, le=30)
    salary_min_sources: int = Field(default=2, ge=2, le=5)
    salary_research_fresh_days: int = Field(default=30, ge=1, le=90)

    # Google Workspace connection for interview emails and calendar events (an Internal OAuth app).
    # GOOGLE_REDIRECT_URI is the callback the browser returns to, e.g. http://localhost:3012/api/staff/google/callback.
    # GOOGLE_TOKEN_KEY encrypts the stored refresh tokens: any long random string (openssl rand -base64 32).
    google_client_id: str = Field(default="", max_length=300)
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = Field(default="", max_length=500)
    google_token_key: SecretStr | None = None
    # Optional company name in interview email subjects.
    interview_company_name: str = Field(default="", max_length=120)

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_redirect_uri and self.google_client_secret
            and self.google_client_secret.get_secret_value() and self.google_token_key and self.google_token_key.get_secret_value())

    local_model_base_url: str = "http://127.0.0.1:8020"
    local_model_api_key: SecretStr | None = None
    local_model_timeout_seconds: int = Field(default=90, ge=1, le=300)

    embedding_provider: str = ""
    embedding_model: str = ""
    embedding_dimensions: int | None = Field(default=None, ge=1, le=16000)
    rerank_provider: str = ""
    rerank_model: str = ""
    candidate_discovery_enabled: bool = True
    candidate_retrieval_top_k: int = Field(default=150, ge=1, le=500)
    candidate_chunks_per_person: int = Field(default=5, ge=1, le=10)
    candidate_rerank_pool: int = Field(default=30, ge=1, le=50)
    candidate_min_similarity: float = Field(default=0.35, ge=-1, le=1, allow_inf_nan=False)
    # Tokens of the role text (title, level, description, responsibilities) the search embeds; the local model reads 2,048.
    candidate_query_tokens: int = Field(default=1500, ge=128, le=1800)
    # Share of the search score from the role text; the rest comes from the criteria by their scorecard weights.
    candidate_context_weight: float = Field(default=0.2, ge=0, le=1, allow_inf_nan=False)
    rag_rerank_enabled: bool = False
    rag_chunk_size: int = Field(default=512, ge=32, le=4096)
    rag_chunk_overlap: int = Field(default=64, ge=0, le=2048)
    rag_retrieval_top_k: int = Field(default=12, ge=1, le=100)
    rag_final_top_n: int = Field(default=5, ge=1, le=100)
    rag_context_max_tokens: int = Field(default=4000, ge=32, le=32000)
    rag_upload_max_bytes: int = Field(default=10485760, ge=1024, le=26214400)
    rag_max_text_chars: int = Field(default=200000, ge=1000, le=1000000)
    rag_max_chunks: int = Field(default=1000, ge=1, le=2000)

    @field_validator("embedding_dimensions", mode="before")
    @classmethod
    def empty_embedding_dimensions(cls, value):
        return None if value == "" else value

    @field_validator("llm_extra_body")
    @classmethod
    def valid_llm_extra_body(cls, value):
        if value.strip():
            try:
                data = json.loads(value)
            except ValueError:
                raise ValueError("LLM_EXTRA_BODY must be a JSON object") from None
            if type(data) is not dict:
                raise ValueError("LLM_EXTRA_BODY must be a JSON object")
            if data.keys() & LLM_CORE_BODY_FIELDS:
                raise ValueError("LLM_EXTRA_BODY cannot override core request fields")
        return value

    @property
    def llm_request_extras(self) -> dict:
        return json.loads(self.llm_extra_body) if self.llm_extra_body.strip() else {"enable_thinking": False}

    @model_validator(mode="after")
    def legacy_llm_settings(self):
        if not (self.llm_api_key and self.llm_api_key.get_secret_value()) and self.dashscope_api_key:
            self.llm_api_key = self.dashscope_api_key
        if "llm_base_url" not in self.model_fields_set and self.dashscope_base_url:
            self.llm_base_url = self.dashscope_base_url
        return self

    @model_validator(mode="after")
    def valid_rag_settings(self):
        if self.rag_chunk_overlap >= self.rag_chunk_size:
            raise ValueError("RAG overlap must be smaller than chunk size")
        if self.rag_final_top_n > self.rag_retrieval_top_k:
            raise ValueError("RAG final count cannot exceed retrieval count")
        return self

    app_env: Literal["development", "test", "production"] = "development"
    # Worker terminal trace of each job: off, summary (ids, counts, scores; no candidate content) or
    # full (adds truncated inputs, outputs and raw model replies; never allowed in production).
    # Unset means summary in development and off elsewhere.
    pipeline_trace: Literal["off", "summary", "full"] | None = None

    @field_validator("pipeline_trace", mode="before")
    @classmethod
    def blank_trace(cls, value):
        return value.strip().lower() or None if isinstance(value, str) else value

    @property
    def trace_level(self):
        level = self.pipeline_trace or ("summary" if self.app_env == "development" else "off")
        return "summary" if level == "full" and self.app_env == "production" else level
    recruitment_automation_enabled: bool = False
    demo_jobs_enabled: bool = False
    job_max_attempts: int = Field(default=2, ge=1, le=10)
    job_retry_base_seconds: int = Field(default=2, ge=1, le=300)
    job_retry_max_seconds: int = Field(default=60, ge=1, le=3600)
    job_max_runtime_seconds: int = Field(default=120, ge=5, le=3600)
    worker_poll_seconds: float = Field(default=1, ge=0.1, le=60)
    worker_heartbeat_seconds: float = Field(default=5, ge=0.1, le=60)
    worker_lease_seconds: int = Field(default=30, ge=2, le=600)
    worker_health_seconds: int = Field(default=20, ge=2, le=600)
    worker_shutdown_grace_seconds: int = Field(default=10, ge=0, le=10)
    worker_health_file: str = "/tmp/wehire-worker-health.json"

    @model_validator(mode="after")
    def valid_trusted_proxies(self):
        for entry in self.trusted_proxies:
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError:
                if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", entry):
                    raise ValueError("Trusted proxies must be IP addresses, CIDR ranges or hostnames") from None
        return self

    @model_validator(mode="after")
    def valid_worker_timing(self):
        if self.worker_lease_seconds <= 2 * self.worker_heartbeat_seconds:
            raise ValueError("Worker lease must exceed twice the heartbeat interval")
        if self.worker_health_seconds <= 2 * max(self.worker_heartbeat_seconds, self.worker_poll_seconds):
            raise ValueError("Worker health timeout must exceed twice the heartbeat/poll interval")
        if self.job_retry_max_seconds < self.job_retry_base_seconds:
            raise ValueError("Retry maximum must be at least the retry base")
        return self

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
