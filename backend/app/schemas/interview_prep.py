"""Interview prep sheet: the AI's follow-up questions for a candidate's weakest criteria, and staff edits."""
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, field_validator

from app.schemas.model_output import MODEL_REPLY
from app.schemas.vacancy import Input

MAX_GAPS = 4
Line = Annotated[str, BeforeValidator(lambda value: " ".join(str(value).split()) if isinstance(value, str) else value)]


class GapQuestion(Input):
    model_config = MODEL_REPLY
    question: Line = Field(min_length=10, max_length=300, description="One question the interviewer asks out loud.")
    look_for: Line = Field(min_length=10, max_length=300, description="What a good answer includes, in one short sentence.")


class GapQuestions(Input):
    model_config = MODEL_REPLY
    criterion_id: int = Field(gt=0, strict=True)
    questions: list[GapQuestion] = Field(min_length=1, max_length=3)

    @field_validator("questions", mode="before")
    @classmethod
    def at_most_three(cls, value):
        """More than three questions are cut instead of failing the reply."""
        return value[:3] if isinstance(value, list) else value


class PrepOutput(Input):
    model_config = MODEL_REPLY
    # Room for repeats and unknown criteria, which keep_known drops, instead of failing the whole reply.
    gaps: list[GapQuestions] = Field(min_length=1, max_length=MAX_GAPS * 3)


class PrepGap(Input):
    """One weak criterion as the model sees it: the scorecard wording, the rating and why, and resume quotes."""
    criterion_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    rating: float = Field(ge=0, le=4)
    why: str = Field(default="", max_length=4000)
    quotes: list[str] = Field(default_factory=list, max_length=3)


class PrepSnapshot(Input):
    application_id: int = Field(gt=0)
    screening_result_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    role_title: str = Field(min_length=1, max_length=200)
    level: str = Field(default="", max_length=16)
    round_name: str = Field(default="", max_length=80)
    gaps: list[PrepGap] = Field(min_length=1, max_length=MAX_GAPS)
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    temperature: float = Field(ge=0, le=1)
    max_tokens: int = Field(ge=1, le=4000)
    timeout_seconds: float = Field(gt=0, le=300)


class PrepResult(Input):
    application_id: int = Field(gt=0)
    screening_result_id: int = Field(gt=0)
    output: PrepOutput
    model_calls: int = Field(ge=1, le=2)


class EditedQuestion(Input):
    question: Line = Field(min_length=3, max_length=300)
    look_for: Line = Field(default="", max_length=300)
    source: Literal["ai", "staff"] = "staff"


class EditedGap(Input):
    criterion_id: int = Field(gt=0, strict=True)
    questions: list[EditedQuestion] = Field(max_length=8)


class PrepEdit(Input):
    """The whole set of gap questions as staff left it: edited, removed or added."""
    gaps: list[EditedGap] = Field(max_length=MAX_GAPS + 8)
