"""Bounded commentary contract: scores stay backend-owned and jobs are illustrative only."""
from typing import Annotated, Literal
from pydantic import Field
from app.schemas.vacancy import Input

Text = Annotated[str, Field(min_length=2, max_length=300)]
Factor = Literal["D", "I", "S", "C"]


class DiscFactorValidationError(ValueError):
    """Code-owned factor diagnostics containing only a code and bounded array indexes."""
    def __init__(self, code, group_index, factor_index):
        if code not in {"disc_factor_not_allowed", "disc_duplicate_factor"}:
            raise ValueError("Unknown DISC validation code")
        self.code = code
        self.path = ["career_exploration", group_index, "factors", factor_index]
        super().__init__(code)


class CareerExploration(Input):
    theme: str = Field(min_length=3, max_length=180, description="Careers combining [aspect] ([factor]) and [aspect] ([factor]); use two distinct allowed factors.")
    factors: list[Factor] = Field(min_length=1, max_length=4)
    activities: list[Text] = Field(default_factory=list, max_length=4, description="Legacy field; omit from new commentary.")
    example_roles: list[Annotated[str, Field(min_length=2, max_length=80)]] = Field(min_length=2, max_length=5)
    illustrative_only: Literal[True]


class DiscCommentary(Input):
    overview: str = Field(min_length=30, max_length=1200)
    work_preferences: list[Text] = Field(default_factory=list, max_length=5, description="Legacy field; omit from new commentary.")
    career_exploration: list[CareerExploration] = Field(min_length=1, max_length=3)
    reflection_questions: list[Text] = Field(default_factory=list, max_length=3, description="Legacy field; omit from new commentary.")
    self_reflection_only: Literal[True]


class DiscReportSnapshot(Input):
    submission_id: int = Field(gt=0)
    application_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    method_id: str
    scores: dict
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float = Field(ge=0, le=1)
    max_tokens: int = Field(ge=1, le=3000)
    timeout_seconds: float = Field(gt=0, le=300)


class DiscReportResult(Input):
    submission_id: int = Field(gt=0)
    method_id: str
    commentary: DiscCommentary
    model_calls: Literal[1] = 1


class DiscReportRequest(Input):
    pass
