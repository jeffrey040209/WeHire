"""Structured facts with source quotations; descriptions may paraphrase. No ranking, inferred tenure or personality fields."""
import re
import unicodedata
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

PARSER_VERSION = "source-parser-v1"
PROMPT_VERSION = "evidence-v3"
SCHEMA_VERSION = "evidence-v1"

class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

class SourceSegment(Contract):
    key: str = Field(pattern=r"^s[0-9]{6}$")
    location: str = Field(min_length=1, max_length=1000)
    page: int | None = Field(default=None, gt=0)
    method: Literal["parser", "vision_ocr"] = "parser"
    text: str = Field(min_length=1, max_length=1000000)

class ParsedDocument(Contract):
    parser_version: Literal["source-parser-v1"] = PARSER_VERSION
    segments: list[SourceSegment] = Field(max_length=10000)
    empty_pages: list[int] = Field(default_factory=list, max_length=500)
    truncated: bool = False
    status: Literal["extracted", "partial_text", "needs_ocr", "no_text", "extraction_failed"]

class Citation(Contract):
    segment_key: str = Field(pattern=r"^s[0-9]{6}$")
    quote: str = Field(min_length=2, max_length=4000)

class Fact(Contract):
    citations: list[Citation] = Field(min_length=1, max_length=8)

class Skill(Fact):
    name: str = Field(min_length=1, max_length=200)

class Employment(Fact):
    employer: str | None = Field(default=None, min_length=1, max_length=300)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    start_date: str | None = Field(default=None, min_length=1, max_length=100)
    end_date: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, min_length=1, max_length=3000)

class Project(Fact):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, min_length=1, max_length=3000)
    technologies: list[str] = Field(default_factory=list, max_length=50)

class Education(Fact):
    institution: str | None = Field(default=None, min_length=1, max_length=300)
    qualification: str | None = Field(default=None, min_length=1, max_length=300)
    field: str | None = Field(default=None, min_length=1, max_length=300)
    start_date: str | None = Field(default=None, min_length=1, max_length=100)
    end_date: str | None = Field(default=None, min_length=1, max_length=100)

class Evidence(Contract):
    skills: list[Skill] = Field(max_length=100)
    employment: list[Employment] = Field(max_length=100)
    projects: list[Project] = Field(max_length=100)
    education: list[Education] = Field(max_length=100)

class ExtractionSnapshot(Contract):
    document_id: int = Field(gt=0)
    document_version: int = Field(gt=0)
    application_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    file_type: Literal["pdf", "docx"]
    parser_version: Literal["source-parser-v1"] = PARSER_VERSION
    prompt_version: str = Field(default=PROMPT_VERSION, min_length=1, max_length=32)
    schema_version: str = Field(default=SCHEMA_VERSION, min_length=1, max_length=32)
    provider: Literal["alibaba"] = "alibaba"
    model: str = Field(min_length=1, max_length=100)
    base_url: str = Field(max_length=500)
    repair_attempts: int = Field(ge=0, le=2)
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout_seconds: int = Field(ge=1, le=60)
    max_bytes: int = Field(gt=0, le=26214400)
    max_pages: int = Field(gt=0, le=500)
    max_uncompressed: int = Field(gt=0, le=52428800)
    max_chars: int = Field(gt=0, le=1000000)
    parse_timeout: int = Field(ge=6, le=30)
    vision_enabled: bool = False
    ocr_max_pages: int = Field(default=5, ge=1, le=20)

class ExtractionResult(Contract):
    document_id: int
    document_version: int
    application_id: int
    configuration_id: int
    source_revision: int
    parser_version: Literal["source-parser-v1"] = PARSER_VERSION
    prompt_version: str = Field(default=PROMPT_VERSION, min_length=1, max_length=32)
    schema_version: str = Field(default=SCHEMA_VERSION, min_length=1, max_length=32)
    provider: Literal["alibaba"] = "alibaba"
    model: str
    segments: list[SourceSegment] = Field(min_length=1, max_length=10000)
    evidence: Evidence
    model_calls: int = Field(gt=0)
    superseded_at_completion: bool = False

    @model_validator(mode="after")
    def supported(self):
        validate_support(self.evidence, self.segments)
        return self

def normal(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()

class SourceSupportError(ValueError):
    """A static reason and code-owned field location; no resume values."""
    def __init__(self, reason, path):
        super().__init__(reason)
        self.path = path


def validate_support(evidence, segments):
    sources = {s.key: s for s in segments}
    if len(sources) != len(segments):
        raise ValueError("Duplicate source identifiers")
    seen = set()
    for kind in ("skills", "employment", "projects", "education"):
        for ordinal, fact in enumerate(getattr(evidence, kind)):
            for citation_index, ref in enumerate(fact.citations):
                source = sources.get(ref.segment_key)
                if source is None or not normal(ref.quote) or normal(ref.quote) not in normal(source.text):
                    raise SourceSupportError("Unsupported source quotation",
                        [kind, ordinal, "citations", citation_index, "quote"])
            values = fact.model_dump(exclude={"citations"})
            nonempty = False
            for field_name, value in values.items():
                for field_index, field in enumerate(value if isinstance(value, list) else [value]):
                    if field is not None:
                        nonempty = True
                        # Semantic faithfulness needs review; do not require lexical equality.
                        if not isinstance(field, str) or not normal(field):
                            raise SourceSupportError("Empty fact field",
                                [kind, ordinal, field_name] + ([field_index] if isinstance(value, list) else []))
            if not nonempty:
                raise ValueError("Empty fact")
            identity = (kind, str(values))
            if identity in seen:
                raise ValueError("Duplicate fact")
            seen.add(identity)


def active_snapshot(snapshot):
    """Use the current contracts at execution, preserving queued task inputs/settings.

    Existing revision labels remain readable metadata, never prompt selectors.
    The stored job payload is not rewritten.
    """
    return snapshot.model_copy(update={"prompt_version": PROMPT_VERSION, "schema_version": SCHEMA_VERSION})
