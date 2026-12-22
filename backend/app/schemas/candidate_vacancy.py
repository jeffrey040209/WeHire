"""Explicit candidate-safe vacancy projection; internal configuration never serialises."""
from pydantic import BaseModel, ConfigDict

class CandidateVacancy(BaseModel):
    id: int
    intake_closed: bool = False
    title: str
    jd: str
    responsibilities: str
    seniority: str
    location: str
    employment_type: str
    work_mode: str = ""
    min_cgpa: float | None = None
    min_experience_years: int | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str = "MYR"
    salary_period: str = "month"
    # Several levels under one title: [{level, min_years, max_years, salary_min, salary_max}].
    levels: list[dict] = []

class VacancyPage(BaseModel):
    items: list[CandidateVacancy]
    total: int
    limit: int
    offset: int

class SelfApplicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

class SelfApplicationResult(BaseModel):
    application_id: int
    vacancy_id: int
    role_title: str
    created: bool
    resume_url: str
    reapply_available_at: str
