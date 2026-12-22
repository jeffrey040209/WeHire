"""Manual vacancy input contracts. Caller cannot supply IDs, status or approval fields."""
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# Company grades in order. There is no mid level; "mid" stays accepted only for older single-level briefs.
LEVELS = ("intern", "junior", "senior", "lead", "manager")
Level = Literal["intern", "junior", "senior", "lead", "manager"]


class LevelBand(Input):
    """One level of a multi-level vacancy: years from min_years up to (not including) max_years."""
    level: Level
    min_years: int = Field(ge=0, le=50)
    max_years: int | None = Field(default=None, ge=1, le=60)
    salary_min: int | None = Field(default=None, ge=0, le=1_000_000_000)
    salary_max: int | None = Field(default=None, ge=0, le=1_000_000_000)

    @model_validator(mode="after")
    def ordered(self):
        if self.max_years is not None and self.max_years <= self.min_years:
            raise ValueError(f"{self.level.title()} must end above {self.min_years} years")
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError(f"{self.level.title()} minimum salary cannot exceed its maximum")
        return self


def level_errors(levels):
    """Levels must be distinct, in grade order and join up with no gaps, so every candidate fits one."""
    if not levels:
        return []
    if len(levels) == 1:
        return ["Pick at least two levels, or use Seniority for one level"]
    names = [band.level for band in levels]
    if len(set(names)) != len(names) or names != sorted(names, key=LEVELS.index):
        return ["List each level once, from the most junior"]
    errors = []
    for band, following in zip(levels, levels[1:]):
        if band.max_years is None:
            errors.append(f"Fill in where {band.level.title()} ends")
        elif following.min_years != band.max_years:
            errors.append(f"{following.level.title()} must start where {band.level.title()} ends ({band.max_years} years)")
    return errors


class RuleInput(Input):
    name: str = Field(min_length=1, max_length=200)
    requirement: str = Field(min_length=1, max_length=4000)


class AnchorInput(Input):
    rating: int = Field(ge=0, le=4, strict=True)
    description: str = Field(min_length=1, max_length=2000)


class CriterionInput(Input):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    weight: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2, allow_inf_nan=False)
    anchors: list[AnchorInput] = Field(default_factory=list, max_length=5)
    # Multi-level vacancies: the level whose scorecard this criterion belongs to. Empty for one level.
    level: Literal["", "intern", "junior", "senior", "lead", "manager"] = ""

    @model_validator(mode="after")
    def distinct_ratings(self):
        if len({a.rating for a in self.anchors}) != len(self.anchors):
            raise ValueError("Rating anchors must be unique")
        return self


class RoleBriefInput(Input):
    title: str = Field(min_length=1, max_length=200)
    jd: str = Field(default="", max_length=20000)
    responsibilities: str = Field(default="", max_length=20000)
    seniority: Literal["", "intern", "junior", "mid", "senior", "lead", "manager"] = ""
    location: str = Field(default="", max_length=200)
    employment_type: Literal["", "full_time", "part_time", "contract", "internship", "temporary"] = ""
    work_mode: Literal["", "on_site", "hybrid", "remote"] = ""
    min_cgpa: float | None = Field(default=None, ge=0, le=4, allow_inf_nan=False)
    min_experience_years: int | None = Field(default=None, ge=0, le=50)
    salary_min: int | None = Field(default=None, ge=0, le=1_000_000_000)
    salary_max: int | None = Field(default=None, ge=0, le=1_000_000_000)
    salary_currency: str = Field(default="MYR", pattern=r"^[A-Z]{3}$")
    salary_period: Literal["month", "year"] = "month"
    levels: list[LevelBand] = Field(default_factory=list, max_length=len(LEVELS))
    posted_title: str = Field(default="", max_length=200)
    ad_url: str = Field(default="", max_length=500, pattern=r"^(https?://\S+)?$")

    @field_validator("min_cgpa")
    @classmethod
    def cgpa_precision(cls, value):
        # Stored as NUMERIC(3,2); round here so saved and snapshotted values compare equal.
        return None if value is None else round(value, 2)

    @model_validator(mode="after")
    def salary_order(self):
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("Minimum salary cannot exceed maximum salary")
        if errors := level_errors(self.levels):
            raise ValueError("; ".join(errors))
        return self


class CreateVacancyInput(RoleBriefInput):
    """The intake channel is fixed at creation; updates cannot change it."""
    is_external: bool = Field(default=False, strict=True)


class UpdateRoleBriefInput(RoleBriefInput):
    revision: int = Field(gt=0, strict=True)


class ConfigurationInput(RoleBriefInput):
    """Internal structured scorecard contract for future generation, not a public write body."""
    missing_evidence_policy: Literal["clarify_then_manual_review"] = "clarify_then_manual_review"
    mandatory_rules: list[RuleInput] = Field(default_factory=list, max_length=50)
    criteria: list[CriterionInput] = Field(default_factory=list, max_length=50)

    @field_validator("mandatory_rules", "criteria")
    @classmethod
    def distinct_names(cls, items):
        # Each level has its own scorecard, so a criterion name may repeat across levels.
        if len({(getattr(item, "level", ""), item.name.casefold()) for item in items}) != len(items):
            raise ValueError("Names must be unique within each group")
        return items


class UpdateConfigurationInput(ConfigurationInput):
    revision: int = Field(gt=0, strict=True)


class RevisionInput(Input):
    revision: int = Field(gt=0, strict=True)


class CloneInput(Input):
    source_version_id: int | None = Field(default=None, gt=0)


class IntakeInput(Input):
    closed: bool = Field(strict=True)


class ChangeTypeInput(Input):
    is_external: bool = Field(strict=True)
