"""Interview scheduling input. Times are typed in Malaysia time; lists are trimmed and blank lines dropped."""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)]


def _lines(value):
    return [item for item in value if item] if isinstance(value, list) else value


class Interviewer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    role: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    # Staff picked from WeHire carry their email, so the calendar event can invite them.
    email: EmailStr | None = None
    # No longer used (HR never rates; see interview_feedback.gives_feedback). Accepted from older saved interviews and
    # dropped, so editing one still works.
    rates: bool | None = Field(default=None, exclude=True)


class Signature(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""


class InterviewDuration(BaseModel):
    duration_minutes: int | None = Field(default=None, ge=15, le=480)
    duration_seconds: int | None = None

    @field_validator("duration_seconds")
    @classmethod
    def valid_duration(cls, value):
        if value is not None and value != 10 and (not 900 <= value <= 28800 or value % 60):
            raise ValueError("Choose 10 seconds or a whole-minute duration from 15 to 480 minutes")
        return value

    @model_validator(mode="after")
    def matching_duration(self):
        if self.duration_minutes is not None and self.duration_seconds is not None and self.duration_minutes * 60 != self.duration_seconds:
            raise ValueError("The interview durations in minutes and seconds must agree")
        return self

    @property
    def length_seconds(self) -> int:
        if self.duration_seconds is not None:
            return self.duration_seconds
        return (self.duration_minutes if self.duration_minutes is not None else 60) * 60


class InterviewInput(InterviewDuration):
    model_config = ConfigDict(extra="forbid")
    round_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    # Local wall-clock time without an offset, e.g. 2027-01-05T10:00, read as Asia/Kuala_Lumpur.
    starts_at: datetime
    mode: Literal["online", "in_person"]
    meeting_link: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    interviewers: list[Interviewer] = Field(min_length=1, max_length=10)
    documents: list[Line] = Field(default_factory=list, max_length=10)
    documents_due: date | None = None
    additional_info: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    preparation: list[Line] = Field(default_factory=list, max_length=15)
    agenda: list[Line] = Field(default_factory=list, max_length=15)
    signature: Signature
    # Create (or keep in step) a Google Calendar event for the interviewers, with a Meet link when online.
    calendar: bool = False

    @field_validator("documents", "preparation", "agenda")
    @classmethod
    def drop_blank_lines(cls, value):
        return _lines(value)

    @field_validator("meeting_link")
    @classmethod
    def link_scheme(cls, value):
        if value and not value.lower().startswith(("https://", "http://")):
            value = f"https://{value}"
        if value and not value.lower().startswith("https://"):
            raise ValueError("Use an https:// meeting link")
        host = value[8:].split("/", 1)[0].split("?", 1)[0] if value else ""
        if value and ("." not in host or host.endswith(".") or " " in value):
            raise ValueError("Check the meeting link")
        return value

    @model_validator(mode="after")
    def consistent(self):
        if self.starts_at.tzinfo is not None:
            self.starts_at = self.starts_at.replace(tzinfo=None)
        if self.mode == "in_person":
            self.meeting_link = ""
            if not self.location:
                raise ValueError("Add the interview location")
        else:
            self.location = ""
            if not self.meeting_link and not self.calendar:
                raise ValueError("Add the meeting link, or create a Google Meet link with the calendar event")
        if not self.documents:
            self.documents_due = None
        return self


class DocumentsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    received: bool


class EmailKind(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["invite", "reschedule", "cancel"] | None = None


class CancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Draft a cancellation email; only offered when the candidate already has the invite.
    notify: bool = True


class PreviewSignature(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""


class PreviewInterviewer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    role: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""


class InterviewPreview(InterviewDuration):
    """The form as it is while being filled in: nothing is required, so the preview can follow every keystroke."""
    model_config = ConfigDict(extra="ignore")
    kind: Literal["invite", "reschedule"] = "invite"
    round_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    starts_at: datetime | None = None
    mode: Literal["online", "in_person"] = "online"
    meeting_link: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    interviewers: list[PreviewInterviewer] = Field(default_factory=list, max_length=10)
    documents: list[Line] = Field(default_factory=list, max_length=10)
    documents_due: date | None = None
    additional_info: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    preparation: list[Line] = Field(default_factory=list, max_length=15)
    agenda: list[Line] = Field(default_factory=list, max_length=15)
    signature: PreviewSignature = Field(default_factory=PreviewSignature)
    calendar: bool = False

    @field_validator("documents", "preparation", "agenda")
    @classmethod
    def drop_blank_lines(cls, value):
        return _lines(value)
