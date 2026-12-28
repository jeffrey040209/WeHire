"""Bounded discovery contracts, independent of submitted applications."""
from typing import Literal
from pydantic import Field, model_validator
from app.schemas.evidence import Contract
from app.schemas.matching import MatchingSnapshot, MatchingResult

MAX_EVALUATION_CANDIDATES = 5


class DiscoveryRequest(Contract):
    configuration_id: int = Field(gt=0, strict=True)


class DiscoveryTask(Contract):
    run_id: int = Field(gt=0, strict=True)
    result_id: int | None = Field(default=None, gt=0, strict=True)


class FrozenCandidate(Contract):
    # A portal applicant's account; None for a resume staff uploaded to an external vacancy.
    candidate_id: int | None = Field(default=None, gt=0, strict=True)
    # Who the person is, as the Candidates page groups them: "user:<id>", "email:<address>" or "app:<id>".
    # Runs from before uploaded resumes were searched have none (their candidate_id is the person).
    person: str | None = Field(default=None, min_length=5, max_length=300)
    matching: MatchingSnapshot | None = None
    # Retain a bounded reference even if the full professional snapshot exceeds matching limits.
    application_id: int = Field(gt=0, strict=True)
    document_id: int = Field(gt=0, strict=True)
    extraction_id: int = Field(gt=0, strict=True)
    failure_code: Literal["source_unavailable", "source_limit"] | None = None


class DiscoveryRetrievalResult(Contract):
    run_id: int = Field(gt=0, strict=True)
    candidates: list[FrozenCandidate] = Field(default_factory=list, max_length=MAX_EVALUATION_CANDIDATES)

    @model_validator(mode="after")
    def unique_people(self):
        if any(c.person is None and c.candidate_id is None for c in self.candidates):
            raise ValueError("Discovery candidates need a person")
        if len({c.person or f"user:{c.candidate_id}" for c in self.candidates}) != len(self.candidates):
            raise ValueError("Duplicate discovery candidates")
        return self


class DiscoveryEvaluationResult(Contract):
    run_id: int = Field(gt=0, strict=True)
    result_id: int = Field(gt=0, strict=True)
    status: Literal["succeeded", "unavailable"]
    matching: MatchingResult | None = None
