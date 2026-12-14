"""Complete forced-choice answers only; no client identity, scoring or arbitrary text."""
from pydantic import Field, model_validator
from app.schemas.vacancy import Input


class DiscAnswer(Input):
    group: int = Field(ge=1, le=28, strict=True)
    most_like: int = Field(ge=0, le=3, strict=True)
    least_like: int = Field(ge=0, le=3, strict=True)

    @model_validator(mode="after")
    def distinct_choices(self):
        if self.most_like == self.least_like:
            raise ValueError("Most and least selections must be different statements")
        return self


class DiscSubmissionInput(Input):
    questionnaire_id: str = Field(min_length=1, max_length=64)
    answers: list[DiscAnswer] = Field(min_length=28, max_length=28)

    @model_validator(mode="after")
    def complete_groups(self):
        if {item.group for item in self.answers} != set(range(1, 29)):
            raise ValueError("Answer every group exactly once")
        return self
