"""Interview competencies: what the HR / culture round rates per vacancy, kept apart from the resume scorecard."""
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from app.schemas.vacancy import Input

MAX_LEVELS = 5
MAX_COMPETENCIES = 8
Line = Annotated[str, BeforeValidator(lambda value: " ".join(str(value).split()) if isinstance(value, str) else value)]
Key = Annotated[str, Field(pattern=r"^[a-z0-9]{4,16}$")]
# The level whose technical interview questions these are; empty on a vacancy with one level.
CriterionLevel = Literal["", "intern", "junior", "senior", "lead", "manager"]


class Competency(Input):
    key: Key | None = None
    name: Line = Field(min_length=2, max_length=120)
    description: Line = Field(default="", max_length=600)
    question: Line = Field(default="", max_length=400)


class CompetenciesEdit(Input):
    """The interview competencies as staff left them. revision is the one they opened, to catch overlapping edits."""
    revision: int = Field(ge=0)
    competencies: list[Competency] = Field(default_factory=list, max_length=MAX_COMPETENCIES)


class CompetenciesApprove(Input):
    revision: int = Field(ge=1)


class CompetencyDefaults(Input):
    competencies: list[Competency] = Field(min_length=1, max_length=MAX_COMPETENCIES)
