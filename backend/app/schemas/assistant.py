"""Bounded assistant inputs. Identity is never a model-supplied argument."""

from datetime import date
from typing import Literal
from pydantic import Field, model_validator
from app.schemas.vacancy import Input


class PageInput(Input):
    limit: int = Field(default=10, ge=1, le=25, strict=True)
    offset: int = Field(default=0, ge=0, le=10000, strict=True)


class VacancyInput(Input):
    vacancy_id: int = Field(gt=0, strict=True)


class ApplicationInput(Input):
    application_id: int = Field(gt=0, strict=True)


class ApplicationListInput(PageInput):
    vacancy_id: int = Field(gt=0, strict=True)
    recommendation: Literal[
        "all",
        "priority_review",
        "standard_review",
        "lower_match",
        "requirement_check",
        "processing_issue",
    ] = "all"
    decision: Literal["all", "not_reviewed", "shortlist", "hold", "reject"] = "all"


class AttachmentListInput(ApplicationInput, PageInput):
    kind: Literal["all", "resume", "disc", "iq"] = "all"
    include_history: bool = False


class AttachmentReference(Input):
    type: Literal["attachment"] = "attachment"
    id: str = Field(pattern=r"^attachment:(resume|disc|iq):[1-9][0-9]*$")
    application_id: int = Field(gt=0, strict=True)
    vacancy_id: int = Field(gt=0, strict=True)
    kind: Literal["resume", "disc", "iq"]
    record_id: int = Field(gt=0, strict=True)
    submission_id: int | None = Field(default=None, gt=0, strict=True)
    version: int = Field(gt=0, strict=True)
    label: str = Field(min_length=1, max_length=400)
    filename: str = Field(min_length=1, max_length=255)
    media_type: Literal["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "image/png", "image/jpeg", "image/webp"]
    size_bytes: int = Field(gt=0, strict=True)
    url: str = Field(min_length=1, max_length=300)


class MetricsInput(Input):
    vacancy_id: int | None = Field(default=None, gt=0)
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def ordered(self):
        if (
            self.start_date
            and self.end_date
            and not 0 <= (self.end_date - self.start_date).days <= 365
        ):
            raise ValueError("Choose an ordered date range up to 366 days")
        return self


class MessageInput(Input):
    content: str = Field(min_length=1, max_length=2000)


class AssistantSnapshot(Input):
    conversation_id: int = Field(gt=0)
    message_id: int = Field(gt=0)
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float | None = None
    max_tokens: int = Field(default=2000, ge=1, le=8000)
    timeout_seconds: int = Field(ge=1, le=60)
    configuration_id: None = None
    source_revision: None = None
    parent_job_id: None = None


class AssistantAnswer(Input):
    kind: Literal["factual", "clarification", "unsupported"]
    answer: str = Field(min_length=1, max_length=6000)
    reference_ids: list[str] = Field(max_length=20)


class AssistantResult(Input):
    attachments: list[AttachmentReference] = Field(default_factory=list, max_length=200)
    answer: str = Field(min_length=1, max_length=6000)
    references: list[dict] = Field(default_factory=list, max_length=20)
