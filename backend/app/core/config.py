from functools import lru_cache
import ipaddress
import re
from typing import Literal
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    dashscope_api_key: SecretStr | None = None
    dashscope_base_url: str = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    scorecard_model: str = Field(default="deepseek-v4.1-flash", min_length=1, max_length=100)
    llm_temperature: float = Field(default=0.1, ge=0, lt=2, allow_inf_nan=False)
    llm_max_tokens: int = Field(default=8000, ge=1, le=32768)
    scorecard_repair_attempts: int = Field(default=1, ge=0, le=2)
    scorecard_timeout_seconds: int = Field(default=45, ge=1, le=60)

    app_env: Literal["development", "test", "production"] = "development"
    recruitment_automation_enabled: bool = False
    demo_jobs_enabled: bool = False
    job_max_attempts: int = Field(default=3, ge=1, le=10)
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
