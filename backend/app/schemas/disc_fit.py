"""Staff-facing DISC role fit: work-style alignment with one role, advisory only. Scores stay backend-owned."""
from typing import Annotated, Literal
from pydantic import Field, model_validator
from app.schemas.vacancy import Input

Point = Annotated[str, Field(min_length=8, max_length=300)]
Topic = Annotated[str, Field(min_length=2, max_length=32)]
QUESTIONS_MIN, QUESTIONS_MAX = 3, 5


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
    strength_topics: list[Topic] = Field(min_length=1, max_length=4, description="A short work-area label for each strength, in the same order.")
    considerations: list[Point] = Field(default_factory=list, max_length=3, description="Where the style may need support or could clash with the role.")
    consideration_topics: list[Topic] = Field(default_factory=list, max_length=3, description="A short work-area label for each consideration, in the same order.")
    interview_questions: list[Point] = Field(default_factory=list, max_length=3, description="One question per consideration, in the same order.")
    strength_questions: list[Point] = Field(default_factory=list, max_length=4, description="One question per strength for the first strengths, in the same order, asking for a real example that confirms it.")
    advisory_only: Literal[True]

    @model_validator(mode="after")
    def _paired(self):
        """Each strength and consideration has its topic, each consideration the question that checks it, and the first
        strengths a question that confirms them, so the page can show them together: QUESTIONS_MIN to QUESTIONS_MAX in
        all. Older saved fits have no topics or strength questions; they are read as stored, never re-validated."""
        if len(self.strength_topics) != len(self.strengths):
            raise ValueError("strength_topics needs exactly one topic per strength, in the same order")
        if len(self.consideration_topics) != len(self.considerations):
            raise ValueError("consideration_topics needs exactly one topic per consideration, in the same order")
        if len(self.interview_questions) != len(self.considerations):
            raise ValueError("interview_questions needs exactly one question per consideration, in the same order")
        if len(self.strength_questions) > len(self.strengths):
            raise ValueError("strength_questions has at most one question per strength, in the same order")
        if not QUESTIONS_MIN <= len(self.interview_questions) + len(self.strength_questions) <= QUESTIONS_MAX:
            raise ValueError(f"interview_questions and strength_questions together need {QUESTIONS_MIN} to {QUESTIONS_MAX} questions")
        return self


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
