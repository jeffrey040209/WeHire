"""Allowlisted development task inputs. No free-form commands, URLs or personal data."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class DemoPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int = Field(default=1, ge=-1000000, le=1000000, strict=True)
    delay_seconds: int = Field(default=0, ge=0, le=30, strict=True)
    transient_failures: int = Field(default=0, ge=0, le=2, strict=True)
    permanent_failure: bool = Field(default=False, strict=True)


class EnqueueJobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vacancy_id: int = Field(gt=0, strict=True)
    application_id: int | None = Field(default=None, gt=0, strict=True)
    task_type: Literal["demo.double"] = "demo.double"
    payload: DemoPayload = Field(default_factory=DemoPayload)


class DemoResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doubled: int = Field(strict=True)
    handler_version: Literal["demo-v1"] = "demo-v1"
