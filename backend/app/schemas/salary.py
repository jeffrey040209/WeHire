"""Salary research contracts; estimates are proposals, never screening inputs."""
from app.schemas.stored_ai import RetiredRepairCompatibility
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import Field, model_validator
from app.schemas.vacancy import Input, RevisionInput

Money = Annotated[Decimal, Field(ge=0, le=1000000000, max_digits=12, decimal_places=2)]
Text = Annotated[str, Field(min_length=1, max_length=2000)]

class ResearchRequest(RevisionInput):
    public_search_confirmed: Literal[True]
    experience_min: int = Field(ge=0, le=60, strict=True)
    experience_max: int = Field(ge=0, le=60, strict=True)
    currency: str = Field(default="MYR", pattern=r"^[A-Z]{3}$")
    period: Literal["month", "year"] = "month"

    @model_validator(mode="after")
    def ordered(self):
        if self.experience_min > self.experience_max:
            raise ValueError("Experience range is reversed")
        return self

class ResearchSnapshot(ResearchRequest, RetiredRepairCompatibility):
    # Frozen server-derived comparison; retained names also read historical snapshots.
    internal_min: Money | None = None
    internal_max: Money | None = None
    comparison_basis: Literal["saved_role_salary"] | None = None
    configuration_id: int
    source_revision: int
    role: dict
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    timeout_seconds: int = Field(ge=1, le=300)

    temperature: float
    max_tokens: int
    parent_job_id: None = None
    as_of: str
    queries: list[str] = Field(min_length=1, max_length=3)
    min_sources: int = Field(ge=2, le=5)

class PublicSource(Input):
    source_id: str
    url: str
    title: str
    excerpt: str
    published_date: str | None = None
    retrieved_at: str
    evidence_kind: Literal["search_excerpt"] = "search_excerpt"

class SalaryEvidence(Input):
    source_id: str
    minimum: Money
    maximum: Money
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    # "unspecified" when the source does not state month/year; such rows are excluded, never guessed.
    period: Literal["month", "year", "unspecified"]
    basis: Literal["base", "total", "unspecified"]
    comparable: bool
    reason: Text
    quote: Text
    # Reversed ranges are excluded per figure by the backend (reversed_range), not schema failures.

class SalaryProposal(Input):
    status: Literal["proposal", "insufficient_evidence"]
    minimum: Money | None
    maximum: Money | None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    period: Literal["month", "year"]
    source_ids: list[str] = Field(max_length=15)
    rationale: Text

    @model_validator(mode="after")
    def valid_range(self):
        if len(set(self.source_ids)) != len(self.source_ids):
            raise ValueError("duplicate_proposal_source")
        if self.status == "proposal":
            if self.minimum is None or self.maximum is None or self.minimum <= 0 or self.minimum > self.maximum or not self.source_ids:
                raise ValueError("invalid_proposal_range")
        elif self.minimum is not None or self.maximum is not None:
            raise ValueError("insufficient_proposal_has_range")
        return self


class Interpretation(Input):
    # Missing only for historical stored results. New model calls must return this field.
    proposal: SalaryProposal | None = None
    evidence: list[SalaryEvidence] = Field(max_length=15)
    summary: Text
    limitations: list[Text] = Field(default_factory=list, max_length=15)

class ResearchResult(Input):
    configuration_id: int
    source_revision: int
    as_of: str
    sources: list[PublicSource] = Field(max_length=15)
    interpretation: Interpretation
    calculation: dict
    stale: bool = False

class ResearchReview(RevisionInput):
    action: Literal["dismiss", "apply"]
    # Accept historical clients' comments; current reviews require no reason.
    reason: str = Field(default="", max_length=2000)
    review_confirmed: Literal[True]
    acknowledge_band_conflict: bool = False


class MarketRole(Input):
    """A role named by staff that is not one of their vacancies; only public, non-personal fields."""
    title: str = Field(min_length=2, max_length=120)
    seniority: Literal["intern", "junior", "mid", "senior", "lead", "manager"] | None = None
    location: str = Field(default="Malaysia", min_length=2, max_length=120)
    employment_type: Literal["full_time", "part_time", "contract", "internship", "temporary"] = "full_time"
    work_mode: Literal["on_site", "hybrid", "remote"] | None = None


class MarketSnapshot(ResearchSnapshot):
    """Market research for a role title: no vacancy version, nothing to apply or go stale."""
    configuration_id: None = None
    source_revision: None = None


class MarketResult(ResearchResult):
    configuration_id: None = None
    source_revision: None = None
