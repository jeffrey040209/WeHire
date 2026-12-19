"""Structured facts with source quotations; descriptions may paraphrase. No ranking, inferred tenure or personality fields."""
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal
from app.schemas.stored_ai import StoredAICompatibility
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

class SourceSegment(Contract):
    key: str = Field(pattern=r"^s[0-9]{6}$")
    location: str = Field(min_length=1, max_length=1000)
    page: int | None = Field(default=None, gt=0)
    method: Literal["parser", "vision_ocr"] = "parser"
    text: str = Field(min_length=1, max_length=1000000)

class ParsedDocument(Contract):
    parser_version: Literal["source-parser-v1"] = "source-parser-v1"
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

class NameClaim(Contract):
    """The candidate's own name as written on the resume, kept apart from Evidence so scoring never sees it."""
    name: str = Field(min_length=2, max_length=120)
    citation: Citation

class ContactClaim(Contract):
    """The candidate's own email or contact number as written on the resume, kept apart from Evidence.
    Loose limits on purpose: a bad value is dropped by supported_email/phone, never fails the extraction."""
    value: str = Field(min_length=1, max_length=1000)
    citation: Citation

class ExtractionOutput(Evidence):
    """What the extraction model returns: professional evidence plus the candidate's own name, email and
    contact number, held separately so scoring never sees them."""
    candidate_name: NameClaim | None = None
    candidate_email: ContactClaim | None = None
    candidate_phone: ContactClaim | None = None

IDENTITY_FIELDS = {"candidate_name", "candidate_email", "candidate_phone"}

@dataclass(frozen=True)
class CandidateIdentity:
    """Who the resume belongs to, as read by the extraction model and checked against the resume text."""
    name: str | None = None
    email: str | None = None
    phone: str | None = None

class ExtractionSnapshot(Contract, StoredAICompatibility):
    document_id: int = Field(gt=0)
    document_version: int = Field(gt=0)
    application_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    file_type: Literal["pdf", "docx"]
    parser_version: Literal["source-parser-v1"] = "source-parser-v1"
    provider: Literal["alibaba"] = "alibaba"
    model: str = Field(min_length=1, max_length=100)
    base_url: str = Field(max_length=500)

    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout_seconds: int = Field(ge=1, le=300)
    max_bytes: int = Field(gt=0, le=26214400)
    max_pages: int = Field(gt=0, le=500)
    max_uncompressed: int = Field(gt=0, le=52428800)
    max_chars: int = Field(gt=0, le=1000000)
    parse_timeout: int = Field(ge=6, le=30)
    vision_enabled: bool = False
    ocr_max_pages: int = Field(default=5, ge=1, le=20)

class ExtractionResult(Contract, StoredAICompatibility):
    document_id: int
    document_version: int
    application_id: int
    configuration_id: int
    source_revision: int
    parser_version: Literal["source-parser-v1"] = "source-parser-v1"
    provider: Literal["alibaba"] = "alibaba"
    model: str
    segments: list[SourceSegment] = Field(min_length=1, max_length=10000)
    evidence: Evidence
    # Older stored results have none of these; they are only used to label external applications.
    candidate_name: str | None = Field(default=None, min_length=2, max_length=120)
    candidate_email: str | None = Field(default=None, max_length=254)
    candidate_phone: str | None = Field(default=None, max_length=32)
    model_calls: int = Field(gt=0)
    superseded_at_completion: bool = False

    @model_validator(mode="after")
    def supported(self):
        validate_support(self.evidence, self.segments)
        if self.candidate_name and not any(name_key(self.candidate_name) in name_key(s.text) for s in self.segments):
            raise ValueError("Candidate name not in source")
        if self.candidate_email and not any(self.candidate_email in name_key(s.text) for s in self.segments):
            raise ValueError("Candidate email not in source")
        if self.candidate_phone and not any(phone_key(self.candidate_phone) in digits(s.text) for s in self.segments):
            raise ValueError("Candidate contact number not in source")
        return self

def normal(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()

def name_key(value):
    return normal(value).casefold()


def supported_name(claim, segments):
    """The claimed name, tidied, when it plausibly is a personal name and appears in its cited segment
    and quotation; otherwise None. A wrong or missing name never fails extraction."""
    if claim is None:
        return None
    name = normal(claim.name).strip(" ,.;:-|")
    words = name.split(" ")
    source = next((s for s in segments if s.key == claim.citation.segment_key), None)
    if (source is None or not 2 <= len(name) <= 120 or not 1 <= len(words) <= 6
            or re.search(r"[@\d/\\:]|https?|www\.", name, re.IGNORECASE)
            or name_key(name) not in name_key(claim.citation.quote)
            or name_key(claim.citation.quote) not in name_key(source.text)):
        return None
    # All-caps headers ("JANE TAN") read better in title case; mixed case is kept as written.
    return name.title() if name.isupper() else name


_EMAIL = re.compile(r"[a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}")


def digits(value):
    return re.sub(r"\D", "", value)


def phone_key(value):
    """Digits without the Malaysian 60 or trunk 0, so +60 11-7220 5882 matches 011-7220 5882 on the resume."""
    d = digits(value)
    return d[2:] if d.startswith("60") else d[1:] if d.startswith("0") else d


def _cited(claim, segments):
    """The cited segment when the claim's quotation is really in it, else None."""
    source = next((s for s in segments if s.key == claim.citation.segment_key), None)
    return source if source is not None and name_key(claim.citation.quote) in name_key(source.text) else None


def supported_email(claim, segments):
    """The model's email, lowercased, when it is a well-formed address inside its cited quotation; else None."""
    if claim is None:
        return None
    email = normal(claim.value).strip(" <>()[],;:").removeprefix("mailto:").casefold()
    if not _EMAIL.fullmatch(email) or email not in name_key(claim.citation.quote) or _cited(claim, segments) is None:
        return None
    return email


def supported_phone(claim, segments):
    """The model's contact number in the stored format (+60 11-7220 5882) when its digits appear together
    in its cited quotation; else None."""
    from app.schemas.profile import clean_phone
    if claim is None:
        return None
    value = normal(claim.value)
    if len(phone_key(value)) < 7 or phone_key(value) not in digits(claim.citation.quote) or _cited(claim, segments) is None:
        return None
    try:
        return clean_phone(value.replace(".", " "))[:32]
    except ValueError:
        return None


def supported_identity(output, segments):
    return CandidateIdentity(supported_name(output.candidate_name, segments),
        supported_email(output.candidate_email, segments), supported_phone(output.candidate_phone, segments))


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
