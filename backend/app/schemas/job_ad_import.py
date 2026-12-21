"""Paste a published job ad, get role form values. The ad is public text; HR reviews before saving."""
from typing import Annotated, Literal
from pydantic import Field
from app.schemas.vacancy import Input, Level

Line = Annotated[str, Field(min_length=1, max_length=1000)]


class AdLevel(Input):
    """One level the ad hires for, with the minimum years it states for that level."""
    level: Level
    min_years: int = Field(ge=0, le=50)


class ImportedAd(Input):
    """What the model reads from the ad. Null or empty whenever the ad does not say."""
    title: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    employment_type: Literal["full_time", "part_time", "contract", "internship", "temporary"] | None = None
    work_mode: Literal["on_site", "hybrid", "remote"] | None = None
    salary_min: int | None = Field(default=None, ge=0, le=1_000_000_000)
    salary_max: int | None = Field(default=None, ge=0, le=1_000_000_000)
    salary_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    salary_period: Literal["month", "year"] | None = None
    seniority: Level | None = None
    levels: list[AdLevel] = Field(default_factory=list, max_length=5)
    min_experience_years: int | None = Field(default=None, ge=0, le=50)
    min_cgpa: float | None = Field(default=None, ge=0, le=4, allow_inf_nan=False)
    about_role: str = Field(default="", max_length=6000)
    responsibilities: list[Line] = Field(default_factory=list, max_length=30)
    requirements: list[Line] = Field(default_factory=list, max_length=30)
    nice_to_have: list[Line] = Field(default_factory=list, max_length=30)
    tech_stack: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=40)
    employment_details: list[Line] = Field(default_factory=list, max_length=10)
    benefits: list[Line] = Field(default_factory=list, max_length=20)


class ImportRequest(Input):
    text: str = Field(min_length=40, max_length=20000)


class ImportSnapshot(Input):
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    text: str = Field(min_length=40, max_length=20000)
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(ge=1, le=32768)
    timeout_seconds: int = Field(ge=1, le=300)


class ImportResult(Input):
    configuration_id: int = Field(gt=0)
    ad: ImportedAd
    model_calls: Literal[1] = 1
