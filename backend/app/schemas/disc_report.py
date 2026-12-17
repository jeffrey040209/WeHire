"""Bounded commentary contract: scores stay backend-owned. How a result relates to a role lives in disc_fit."""
from typing import Annotated, Literal
from pydantic import ConfigDict, Field
from app.schemas.vacancy import Input

Text = Annotated[str, Field(min_length=2, max_length=300)]


class DiscCommentary(Input):
    # Older reports also stored career_exploration (job-title themes); it is no longer generated or shown,
    # so it is dropped on read rather than rejected. Saved rows are append-only and keep it.
    model_config = ConfigDict(extra="ignore")
    overview: str = Field(min_length=30, max_length=1200)
    work_preferences: list[Text] = Field(default_factory=list, max_length=5, description="Legacy field; omit from new commentary.")
    reflection_questions: list[Text] = Field(default_factory=list, max_length=3, description="Legacy field; omit from new commentary.")
    self_reflection_only: Literal[True]


class DiscReportSnapshot(Input):
    submission_id: int = Field(gt=0)
    application_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    method_id: str
    scores: dict
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float = Field(ge=0, le=1)
    max_tokens: int = Field(ge=1, le=3000)
    timeout_seconds: float = Field(gt=0, le=300)


class DiscReportResult(Input):
    submission_id: int = Field(gt=0)
    method_id: str
    commentary: DiscCommentary
    model_calls: Literal[1] = 1


class DiscReportRequest(Input):
    pass
