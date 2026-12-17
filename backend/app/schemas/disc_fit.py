"""Staff-facing DISC role fit: work-style alignment with one role, advisory only. Scores stay backend-owned."""
from typing import Annotated, Literal
from pydantic import Field
from app.schemas.vacancy import Input

Point = Annotated[str, Field(min_length=8, max_length=300)]


class RoleBrief(Input):
    title: str = Field(min_length=1, max_length=200)
    seniority: str = Field(default="", max_length=32)
    employment_type: str = Field(default="", max_length=32)
    work_mode: str = Field(default="", max_length=16)
    jd: str = Field(default="", max_length=8000)
    responsibilities: str = Field(default="", max_length=8000)


class DiscRoleFit(Input):
    profile: str = Field(min_length=30, max_length=900, description="Third-person personality summary for recruiters.")
    alignment: Literal["strong", "partial", "limited"] = Field(description="How closely the work style matches what the role asks for day to day.")
    summary: str = Field(min_length=20, max_length=500, description="Why the alignment was chosen, tied to this role.")
    strengths: list[Point] = Field(min_length=1, max_length=4, description="Where the work style suits the role's demands.")
    considerations: list[Point] = Field(default_factory=list, max_length=3, description="Where the style may need support or could clash with the role.")
    interview_questions: list[Point] = Field(min_length=1, max_length=3, description="Questions to check the considerations in interview.")
    advisory_only: Literal[True]


class DiscFitSnapshot(Input):
    application_id: int = Field(gt=0)
    submission_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    method_id: str
    scores: dict
    role: RoleBrief
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float = Field(ge=0, le=1)
    max_tokens: int = Field(ge=1, le=3000)
    timeout_seconds: float = Field(gt=0, le=300)


class DiscFitResult(Input):
    application_id: int = Field(gt=0)
    submission_id: int = Field(gt=0)
    fit: DiscRoleFit
    model_calls: Literal[1] = 1


class DiscFitRequest(Input):
    pass
