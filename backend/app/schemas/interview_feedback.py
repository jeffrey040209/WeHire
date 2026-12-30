"""Interview feedback: what staff and interviewers send when choosing the form, filling it in and sharing links."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.schemas.vacancy import Input

Kind = Literal["technical", "hr", "both"]
Recommendation = Literal["strong_no", "no", "yes", "strong_yes"]
Decision = Literal["next_round", "offer", "hold", "reject"]
MAX_ITEMS = 40
MAX_POINTS = 12
# Form item keys: a section letter and the question or competency key, e.g. "t1a2b3c4d".
ItemKey = Annotated[str, Field(pattern=r"^[th][a-z0-9]{4,16}$")]
InterviewerKey = Annotated[str, Field(min_length=1, max_length=330)]


class Answer(Input):
    """One question or competency: a rating of 1 to 4, or skipped when it was not asked."""
    rating: int | None = Field(default=None, ge=1, le=4)
    skipped: bool = False
    heard: list[Annotated[int, Field(ge=0, lt=MAX_POINTS)]] = Field(default_factory=list, max_length=MAX_POINTS)
    # Input trims the ends; line breaks inside are kept.
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def one_choice(self):
        if self.skipped and self.rating is not None:
            raise ValueError("Choose a rating or Didn't ask, not both.")
        self.heard = sorted(set(self.heard))
        return self


class FeedbackEdit(Input):
    """The form as the interviewer left it. revision is the one they opened; submit makes it final."""
    revision: int = Field(ge=0)
    answers: dict[ItemKey, Answer] = Field(default_factory=dict, max_length=MAX_ITEMS)
    recommendation: Recommendation | None = None
    summary: str = Field(default="", max_length=4000)
    submit: bool = False


class StaffFeedbackEdit(FeedbackEdit):
    """Staff save their own feedback, or enter it for another interviewer on the panel."""
    interviewer: InterviewerKey


class FormChoice(Input):
    kind: Kind


class LinkTarget(Input):
    interviewer: InterviewerKey


class LinkSettings(Input):
    """How many days a new personal feedback link works (admins only)."""
    days: int = Field(ge=1, le=90, strict=True)


class DecisionChoice(Input):
    """What happens after the round, with an optional reason staff can read later."""
    decision: Decision
    remark: str = Field(default="", max_length=2000)
