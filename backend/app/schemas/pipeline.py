"""Explicit staff opt-in to the complete vacancy preparation graph."""
from pydantic import Field, model_validator
from app.schemas.drafting import DEFAULT_INTERVIEW_QUESTION_COUNT, MAX_INTERVIEW_QUESTIONS
from app.schemas.vacancy import RevisionInput
from app.schemas.salary import ResearchRequest

class PreparationRequest(RevisionInput):
    short_brief: str = Field(default="", max_length=4000)
    draft_vacancy: bool = True
    salary: ResearchRequest | None = None
    # Old role-level interview drafts, shown nowhere any more: off unless a plan asks for them.
    draft_interviews: bool = False
    question_count: int = Field(default=DEFAULT_INTERVIEW_QUESTION_COUNT, ge=1, le=MAX_INTERVIEW_QUESTIONS, strict=True)

    @model_validator(mode="after")
    def consistent(self):
        if self.draft_vacancy and not self.short_brief.strip():
            raise ValueError("Provide a short brief for vacancy drafting")
        if self.salary and self.salary.revision != self.revision:
            raise ValueError("Salary settings must use the current configuration revision")
        return self
