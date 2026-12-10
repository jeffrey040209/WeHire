"""Part 1 retrieval only: no suitability scores, categories or recruitment mutations."""
from typing import Literal
from pydantic import Field
from app.schemas.evidence import Contract


class CandidateIndexSnapshot(Contract):
    extraction_id: int = Field(gt=0)
    profile: dict


class IndexedFact(Contract):
    fact_id: int = Field(gt=0)
    source_ids: list[int] = Field(min_length=1, max_length=8)
    text: str = Field(min_length=1, max_length=12000)


class CandidateIndexResult(Contract):
    extraction_id: int = Field(gt=0)
    status: Literal["ready", "superseded", "awaiting_configuration", "empty"]
    chunks: list[IndexedFact] = Field(default_factory=list, max_length=800)
    vectors: list[list[float]] = Field(default_factory=list, max_length=800)


class CandidatePreviewRequest(Contract):
    configuration_id: int = Field(gt=0, strict=True)
    limit: int = Field(default=10, ge=1, le=10, strict=True)
