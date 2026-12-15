"""Option choices only; no client clock, identity, score or answer key."""
from pydantic import Field, model_validator
from app.schemas.vacancy import Input


class IqAnswer(Input):
    question: int = Field(ge=1, le=35, strict=True)
    choice: int = Field(ge=0, le=5, strict=True)


class IqAnswersInput(Input):
    """Any subset of questions; an unanswered question scores zero."""
    questionnaire_id: str = Field(min_length=1, max_length=64)
    answers: list[IqAnswer] = Field(max_length=35)

    @model_validator(mode="after")
    def unique_questions(self):
        if len({item.question for item in self.answers}) != len(self.answers):
            raise ValueError("Answer each question at most once")
        return self


class IqStartInput(Input):
    questionnaire_id: str = Field(min_length=1, max_length=64)
