"""Bounded assistant inputs. Identity is never a model-supplied argument."""

from datetime import date
from typing import Annotated, Literal
from pydantic import BeforeValidator, Field, field_validator, model_validator
from app.schemas.model_output import MODEL_REPLY, label
from app.schemas.drafting import DEFAULT_INTERVIEW_QUESTION_COUNT, MAX_INTERVIEW_QUESTIONS
from app.schemas.vacancy import Input


class PageInput(Input):
    limit: int = Field(default=10, ge=1, le=25, strict=True)
    offset: int = Field(default=0, ge=0, le=10000, strict=True)


class VacancyListInput(PageInput):
    # A staff member's whole assignment list normally fits on one page.
    limit: int = Field(default=25, ge=1, le=25, strict=True)


class VacancyInput(Input):
    vacancy_id: int = Field(gt=0, strict=True)


class ApplicationInput(Input):
    application_id: int = Field(gt=0, strict=True)


class ApplicationListInput(PageInput):
    limit: int = Field(default=25, ge=1, le=25, strict=True)
    # Omitted: every assigned vacancy, so cross-vacancy questions take one call, not one per vacancy.
    vacancy_id: int | None = Field(default=None, gt=0, strict=True)
    recommendation: Literal[
        "all",
        "priority_review",
        "standard_review",
        "lower_match",
        "requirement_check",
        "screening_in_progress",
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


class ResultReference(Input):
    """A built-in DISC/IQ result the chat draws from the staff assessments endpoint. It carries no
    scores, so a saved message always shows the current, access-checked result."""
    type: Literal["result"] = "result"
    id: str = Field(pattern=r"^result:(disc|iq):[1-9][0-9]*$")
    application_id: int = Field(gt=0, strict=True)
    vacancy_id: int = Field(gt=0, strict=True)
    kind: Literal["disc", "iq"]
    label: str = Field(min_length=1, max_length=200)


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
    timeout_seconds: int = Field(ge=1, le=300)
    configuration_id: None = None
    source_revision: None = None
    parent_job_id: None = None


# A full 25-row list page can cite 25 applications, up to 25 vacancies and the scope reference.
MAX_REFERENCES = 60


class AssistantAnswer(Input):
    model_config = MODEL_REPLY
    kind: Annotated[Literal["factual", "clarification", "unsupported"], BeforeValidator(
        lambda value: (label(value) if label(value) in ("factual", "clarification", "unsupported") else "clarification")
        if isinstance(value, str) else value)]
    answer: str = Field(min_length=1, max_length=6000, description=(
        "Plain text for the chat. One direct opening sentence; lists with each item on its own line "
        "starting with '- ' (or '1. ' for ordered steps); optional bold label lines such as '**Gaps**' "
        "above a list; blank lines between groups; **bold** for a few key facts. No tables, headings or links."))
    reference_ids: list[str] = Field(max_length=MAX_REFERENCES)

    @field_validator("answer", mode="before")
    @classmethod
    def bounded_answer(cls, value):
        return value.strip()[:5999] + "…" if isinstance(value, str) and len(value.strip()) > 6000 else value

    @field_validator("reference_ids", mode="before")
    @classmethod
    def bounded_references(cls, value):
        """Ids written as numbers are read as text; a list over the limit is cut. Unknown ids are dropped later."""
        if not isinstance(value, list):
            return value
        return [str(item) for item in value if isinstance(item, (str, int)) and not isinstance(item, bool)][:MAX_REFERENCES]


class AssistantResult(Input):
    attachments: list[AttachmentReference] = Field(default_factory=list, max_length=200)
    results: list[ResultReference] = Field(default_factory=list, max_length=10)
    actions: list["ActionProposal"] = Field(default_factory=list, max_length=5)
    answer: str = Field(min_length=1, max_length=6000)
    references: list[dict] = Field(default_factory=list, max_length=MAX_REFERENCES)


# ---- Read: side-by-side comparison -------------------------------------------------------------

class CompareInput(Input):
    application_ids: list[Annotated[int, Field(gt=0, strict=True)]] = Field(min_length=2, max_length=5)

    @field_validator("application_ids")
    @classmethod
    def distinct(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("List each application once")
        return value


# ---- Action proposals: the model prepares a card; only staff confirmation executes it ----------

Outcome = Literal["shortlist", "hold", "reject"]
ActionTool = Literal["record_decision", "reassess_matching", "draft_interview_questions",
    "revise_vacancy_draft", "start_salary_research", "find_potential_candidates"]
Years = Annotated[int, Field(ge=0, le=60, strict=True)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class DecisionProposalInput(ApplicationInput):
    outcome: Outcome | None = None
    remark: str | None = Field(default=None, max_length=1000)


class ReassessInput(ApplicationInput):
    scope: Literal["matching", "recommendation"] = "matching"


class InterviewQuestionsInput(ApplicationInput):
    question_count: int = Field(default=DEFAULT_INTERVIEW_QUESTION_COUNT, ge=1, le=MAX_INTERVIEW_QUESTIONS, strict=True)
    instruction: str = Field(default="", max_length=1000)


class VacancyRevisionInput(VacancyInput):
    instruction: str = Field(min_length=3, max_length=1000)


class SalaryResearchInput(Input):
    # An assigned vacancy (result can be applied to its draft) or, when staff name a role that is not one
    # of their vacancies, its title plus stated seniority/location/employment type (informational only).
    vacancy_id: int | None = Field(default=None, gt=0, strict=True)
    # Not "title": that name is also a JSON Schema keyword and the provider rejected the tool schema.
    role_title: str | None = Field(default=None, min_length=2, max_length=120)
    seniority: Literal["intern", "junior", "mid", "senior", "lead", "manager"] | None = None
    location: str | None = Field(default=None, min_length=2, max_length=120)
    employment_type: Literal["full_time", "part_time", "contract", "internship", "temporary"] | None = None
    experience_min: Years | None = None
    experience_max: Years | None = None
    currency: Currency | None = None
    period: Literal["month", "year"] | None = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.vacancy_id is None) == (self.role_title is None):
            raise ValueError("Pass vacancy_id for an assigned vacancy, or role_title for any other role, not both")
        return self


class DecisionEdits(Input):
    outcome: Outcome
    remark: str | None = Field(default=None, max_length=4000)


class InterviewEdits(Input):
    question_count: int = Field(ge=1, le=MAX_INTERVIEW_QUESTIONS, strict=True)
    instruction: str = Field(default="", max_length=4000)


class RevisionEdits(Input):
    instruction: str = Field(min_length=1, max_length=4000)


class SalaryEdits(Input):
    experience_min: Years
    experience_max: Years
    currency: Currency = "MYR"
    period: Literal["month", "year"] = "month"

    @model_validator(mode="after")
    def ordered(self):
        if self.experience_min > self.experience_max:
            raise ValueError("Experience range is reversed")
        return self


class NoEdits(Input):
    pass


class ConfirmInput(Input):
    edits: dict = Field(default_factory=dict)


class ActionDetail(Input):
    label: str = Field(min_length=1, max_length=60)
    value: str = Field(min_length=1, max_length=300)


class ActionProposal(Input):
    """Display text and frozen parameters come from scoped records, never from model prose."""
    tool: ActionTool
    # None only for a market salary card (a role title, no vacancy).
    vacancy_id: int | None = Field(default=None, gt=0, strict=True)
    application_id: int | None = Field(default=None, gt=0, strict=True)
    title: str = Field(min_length=1, max_length=80)
    subject: str = Field(min_length=1, max_length=300)
    details: list[ActionDetail] = Field(default_factory=list, max_length=10)
    note: str = Field(min_length=1, max_length=600)
    params: dict
    defaults: dict
    url: str | None = Field(default=None, pattern=r"^/(?:staff(?:[/?][A-Za-z0-9_=&/?-]*)?|admin/vacancies/[1-9][0-9]*\?tab=potential)$", max_length=200)


AssistantResult.model_rebuild()
