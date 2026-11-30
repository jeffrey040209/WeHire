"""Explicit candidate-safe vacancy projection; internal configuration never serialises."""
from pydantic import BaseModel, ConfigDict

class CandidateVacancy(BaseModel):
    id: int
    title: str
    jd: str
    responsibilities: str
    seniority: str
    location: str
    employment_type: str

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
