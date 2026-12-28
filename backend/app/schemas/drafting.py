"""Structured vacancy and interview proposals; no model-owned approval fields."""
from app.schemas.stored_ai import RetiredRepairCompatibility
from typing import Annotated, Literal
from pydantic import Field, StringConstraints, field_validator, model_validator
from app.schemas.model_output import MODEL_REPLY, ModelId
from app.schemas.vacancy import Input, RoleBriefInput, AnchorInput, RevisionInput, LEVELS
from app.schemas.vacancy_context import ContextSnapshot

Text = Annotated[str, Field(min_length=1, max_length=2000)]
DEFAULT_INTERVIEW_QUESTION_COUNT = 3
# question_count is per level (a multi-level vacancy gets that many for each level), at most this many.
MAX_INTERVIEW_QUESTIONS = 8
# Every level's questions come from one call, so all of them together stay within this total.
MAX_INTERVIEW_TOTAL = 30


def interview_levels(levels):
    """The levels a multi-level vacancy's interview questions are grouped by, junior first; empty for a
    single-level vacancy (its criteria carry no level, or all the same one)."""
    found = {level for level in levels if level}
    return [level for level in LEVELS if level in found] if len(found) > 1 else []


def per_level_count(question_count, levels):
    """Questions per level: the requested count, at most MAX_INTERVIEW_QUESTIONS, and lowered when every
    level together would pass MAX_INTERVIEW_TOTAL."""
    count = min(question_count, MAX_INTERVIEW_QUESTIONS)
    return min(count, MAX_INTERVIEW_TOTAL // len(levels)) if levels else count


class EmployerFacts(Input):
    """Legacy request/snapshot field; the UI no longer sends it and new prompts ignore it."""
    company_information: str = Field(default="", max_length=2000)
    contract_type: str = Field(default="", max_length=200)
    work_mode: str = Field(default="", max_length=200)
    working_days: str = Field(default="", max_length=200)
    benefits: list[Text] = Field(default_factory=list, max_length=15)


class SourceCitation(Input):
    chunk_id: int = Field(gt=0, strict=True)
    # Original source passage is attached by the backend, not written by the model.
    quote: Annotated[str, StringConstraints(strip_whitespace=False)] = Field(min_length=1, max_length=1000000)


class RoleMetadata(Input):
    seniority: Literal["", "intern", "junior", "mid", "senior", "lead", "manager"] = ""
    location: str = Field(default="", max_length=200)
    employment_type: Literal["", "full_time", "part_time", "contract", "internship", "temporary"] = ""
    work_mode: Literal["", "on_site", "hybrid", "remote"] = ""


Tech = Annotated[str, Field(min_length=1, max_length=100)]


class SalaryRange(Input):
    minimum: int = Field(ge=0, le=1_000_000_000, strict=True)
    maximum: int = Field(ge=0, le=1_000_000_000, strict=True)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    period: Literal["month", "year"]

    @model_validator(mode="after")
    def ordered(self):
        if self.minimum > self.maximum:
            raise ValueError("Minimum salary cannot exceed maximum salary")
        return self


class VacancyContent(Input):
    title: str = Field(min_length=1, max_length=200)
    salary_range: SalaryRange | None = None
    about_role: str = Field(min_length=1, max_length=6000)
    highlights: list[Annotated[str, Field(min_length=2, max_length=160)]] = Field(
        default_factory=list, max_length=24,
        description="Short exact phrases from the vacancy prose to display in bold; presentation only.",
    )
    responsibilities: list[Text] = Field(min_length=1, max_length=15)
    essential_requirements: list[Text] = Field(min_length=1, max_length=15)
    desirable_requirements: list[Text] = Field(max_length=15)
    skill_tags: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=20)
    # Defaults keep earlier stored proposals valid. Project items must be named in a sent passage.
    project_tech_stack: list[Tech] = Field(default_factory=list, max_length=20)
    common_tech_stack: list[Tech] = Field(default_factory=list, max_length=20)
    assumptions: list[Text] = Field(max_length=20)
    citations: list[SourceCitation] = Field(max_length=30)


class VacancyProposal(VacancyContent):
    @model_validator(mode="before")
    @classmethod
    def read_historical_details(cls, value):
        # Only retire this known historical field; all other extra fields stay forbidden.
        if isinstance(value, dict):
            return {key: item for key, item in value.items() if key != "missing_details"}
        return value

    # Read historical results without allowing these model values to modify staff inputs.
    role_details: RoleMetadata = Field(default_factory=RoleMetadata)


class SourceSelection(Input):
    model_config = MODEL_REPLY
    chunk_id: Annotated[int, ModelId] = Field(gt=0, strict=True)


_VACANCY_LISTS = {"responsibilities": 15, "essential_requirements": 15, "desirable_requirements": 15, "skill_tags": 20,
    "project_tech_stack": 20, "common_tech_stack": 20, "assumptions": 20, "citations": 30}


class VacancyModelProposal(VacancyContent):
    """Provider contract: select source IDs; never ask the LLM to copy text. Extra keys are ignored, lists over
    their limit are cut, highlights that cannot be shown are dropped and an unreadable salary is dropped (a readable
    one must still equal the staff range, see drafting_common.settle)."""
    model_config = MODEL_REPLY
    citations: list[SourceSelection] = Field(max_length=30)

    @model_validator(mode="before")
    @classmethod
    def tidy(cls, value):
        if not isinstance(value, dict):
            return value
        if value.get("salary_range") is not None:
            try:
                SalaryRange.model_validate(value["salary_range"])
            except ValueError:
                value = {**value, "salary_range": None}  # unreadable pay is dropped: staff own the salary
        for name, limit in _VACANCY_LISTS.items():
            if isinstance(value.get(name), list):
                value[name] = [item for item in value[name] if not isinstance(item, str) or item.strip()][:limit]
        if isinstance(value.get("highlights"), list):
            value["highlights"] = [h for h in value["highlights"] if not isinstance(h, str) or 2 <= len(h.strip()) <= 160][:24]
        return value


class InterviewCriterion(Input):
    criterion_id: int = Field(gt=0, strict=True)
    name: Text
    description: str = Field(max_length=4000)
    weight: str
    anchors: list[AnchorInput]
    # Multi-level vacancies: the level whose scorecard this criterion belongs to.
    level: str = Field(default="", max_length=16)


class InterviewQuestion(Input):
    model_config = MODEL_REPLY
    question: Text
    topic: str = Field(min_length=1, max_length=200)
    purpose: Text
    criterion_ids: list[Annotated[int, ModelId, Field(gt=0, strict=True)]] = Field(max_length=30)
    # Multi-level vacancies: the level this question is for; empty for a single-level vacancy.
    level: str = Field(default="", max_length=16)
    expected_indicators: list[Text] = Field(min_length=1, max_length=8)
    follow_ups: list[Text] = Field(max_length=4)

    @field_validator("expected_indicators", "follow_ups", mode="before")
    @classmethod
    def bounded(cls, value, info):
        """Lists over their limit are cut and blank items dropped, instead of failing the draft."""
        if not isinstance(value, list):
            return value
        return [item for item in value if not isinstance(item, str) or item.strip()][:8 if info.field_name == "expected_indicators" else 4]


class InterviewProposal(Input):
    model_config = MODEL_REPLY
    questions: list[InterviewQuestion] = Field(min_length=1, max_length=MAX_INTERVIEW_TOTAL)
    assumptions: list[Text] = Field(max_length=20)


class DraftRequest(RevisionInput):
    brief: RoleBriefInput | None = None
    short_brief: str = Field(default="", max_length=4000)
    instruction: str = Field(default="", max_length=4000)
    parent_job_id: int | None = Field(default=None, gt=0, strict=True)
    application_id: int | None = Field(default=None, gt=0, strict=True)
    question_count: int = Field(default=DEFAULT_INTERVIEW_QUESTION_COUNT, ge=1, le=MAX_INTERVIEW_QUESTIONS, strict=True)
    facts: EmployerFacts = Field(default_factory=EmployerFacts)
    # Vacancy drafts only: once staff save this description, regenerate the scorecard from it
    # ("Update description and scorecard" after new Knowledge Base files).
    then_scorecard: bool = False

    @model_validator(mode="after")
    def revision_pair(self):
        if bool(self.instruction) != bool(self.parent_job_id):
            raise ValueError("Revision requires an instruction and parent job")
        return self


class DraftSnapshot(Input, RetiredRepairCompatibility):
    kind: Literal["vacancy", "interview"]
    configuration_id: int = Field(gt=0, strict=True)
    source_revision: int = Field(gt=0, strict=True)
    brief: RoleBriefInput
    short_brief: str = Field(max_length=4000)
    facts: EmployerFacts
    criteria: list[InterviewCriterion] = Field(default_factory=list, max_length=50)
    question_count: int = Field(default=DEFAULT_INTERVIEW_QUESTION_COUNT, ge=1, le=15)
    context: ContextSnapshot | None = None
    then_scorecard: bool = False
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str

    timeout_seconds: int = Field(ge=1, le=300)
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(ge=1, le=32768)
    parent_job_id: int | None = None
    instruction: str = ""
    previous_proposal: dict | None = None


class DraftResult(Input):
    @model_validator(mode="before")
    @classmethod
    def read_historical_proposal(cls, value):
        if isinstance(value, dict) and value.get("kind") == "vacancy" and isinstance(value.get("proposal"), dict):
            return {**value, "proposal": {key: item for key, item in value["proposal"].items()
                                         if key != "missing_details"}}
        return value

    kind: Literal["vacancy", "interview"]
    configuration_id: int
    source_revision: int
    provider: Literal["alibaba"]
    model: str
    proposal: dict
    source_references: list[dict] = Field(default_factory=list)
    model_calls: int = Field(ge=1, le=3)
    stale_at_completion: bool = False


class ReviewRequest(RevisionInput):
    review_confirmed: Literal[True]


class ApplyVacancyRequest(ReviewRequest):
    brief: RoleBriefInput | None = None
