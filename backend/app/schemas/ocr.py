"""Resume page transcription returned by the vision model."""
from pydantic import Field, model_validator
from app.schemas.evidence import Contract


class Transcription(Contract):
    text: str | None = Field(default=None, max_length=20000)
    readable: bool

    @model_validator(mode="after")
    def coherent(self):
        if self.readable and not (self.text and self.text.strip()):
            raise ValueError("Empty transcription")
        if not self.readable and self.text is not None:
            raise ValueError("Unreadable text must be null")
        return self
