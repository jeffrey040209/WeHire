"""Provider-independent indexing and retrieval contracts."""
from typing import Literal, Annotated
from pydantic import Field
from app.schemas.vacancy import Input
from app.schemas.evidence import Contract


class Chunk(Contract):
    ordinal: int = Field(gt=0)
    segment_key: str = Field(min_length=1, max_length=7)
    location: str = Field(min_length=1, max_length=1000)
    page: int | None
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    token_count: int = Field(gt=0)
    text: str = Field(min_length=1)


class IndexSnapshot(Input):
    document_id: int = Field(gt=0)
    version_id: int = Field(gt=0)
    version: int = Field(gt=0)
    profile: dict
    limits: dict


class IndexResult(Input):
    version_id: int
    status: Literal["ready", "awaiting_configuration", "needs_ocr", "superseded"]
    chunks: list[Chunk] = Field(default_factory=list, max_length=2000)
    vectors: list[list[float]] = Field(default_factory=list, max_length=2000)


class RetrievalRequest(Input):
    document_ids: list[Annotated[int, Field(gt=0, strict=True)]] = Field(min_length=1, max_length=20)
    query: str = Field(min_length=1, max_length=4000)
