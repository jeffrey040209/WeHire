"""Job offer input: what HR records, and the offer email's editable parts. Lists drop blank lines."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.schemas.interview import Signature

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)]


class OfferInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    salary: Decimal | None = Field(default=None, ge=0, le=Decimal("9999999999.99"), decimal_places=2)
    salary_period: Literal["month", "year"] = "month"
    start_date: date | None = None
    reply_by: date | None = None
    documents: list[Line] = Field(default_factory=list, max_length=10)
    guideline: list[Line] = Field(default_factory=list, max_length=15)
    password_hint: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    cc: list[EmailStr] = Field(default_factory=list, max_length=10)
    signature: Signature

    @field_validator("documents", "guideline")
    @classmethod
    def drop_blank_lines(cls, value):
        return [item for item in value if item]

    @field_validator("cc")
    @classmethod
    def distinct_addresses(cls, value):
        seen, out = set(), []
        for address in value:
            if address.lower() not in seen:
                seen.add(address.lower())
                out.append(address)
        return out


class OfferResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["accepted", "declined"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
