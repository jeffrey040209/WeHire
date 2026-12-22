"""Structured facts with source quotations; descriptions may paraphrase. No ranking, inferred tenure or personality fields."""
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal
from app.schemas.profile import clean_phone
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
    # A long job can have many bullet points; 20 leaves room while still bounding the output.
    citations: list[Citation] = Field(min_length=1, max_length=20)

class Skill(Fact):
    name: str = Field(min_length=1, max_length=200)

EmploymentType = Literal["full_time", "part_time", "internship", "contract", "freelance"]
# A calendar month as YYYY-MM between 1950 and 2099.
MONTH = r"^(19[5-9][0-9]|20[0-9]{2})-(0[1-9]|1[0-2])$"

class Employment(Fact):
    employer: str | None = Field(default=None, min_length=1, max_length=300)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    start_date: str | None = Field(default=None, min_length=1, max_length=100)
    end_date: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, min_length=1, max_length=3000)
    # Read by the model from any wording or language ("Latihan Industri", "Ogos 2022 - kini"); older results
    # have none of these keys. Counting years from them is done by code (app.services.experience), never here.
    employment_type: EmploymentType | None = None
    start_month: str | None = Field(default=None, pattern=MONTH)
    end_month: str | None = Field(default=None, pattern=rf"{MONTH[:-1]}|^present$")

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
    # CGPA/GPA exactly as written ("3.65/4.00"); older results have none. Checked by rules, never scored here.
    grade: str | None = Field(default=None, min_length=1, max_length=100)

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


class RelevanceRole(Contract):
    """The vacancy an extraction's jobs are judged against, frozen when the extraction is queued."""
    title: str = Field(min_length=1, max_length=200)
    jd: str = Field(default="", max_length=20000)
    responsibilities: str = Field(default="", max_length=20000)


class JobRelevance(Contract):
    """How one employment entry (numbered from 1 in extraction order) relates to the vacancy, judged twice:
    in_field: the job is in the vacancy's discipline (e.g. software and IT work for an AI role); these years
      are checked against the minimum years.
    relevant: the job's work is the vacancy's specialisation (e.g. AI or automation work); these years place
      the level. Specialist work is always in the field."""
    job: int = Field(ge=1, le=100)
    in_field: bool
    relevant: bool
    reason: str = Field(min_length=1, max_length=300)

    @model_validator(mode="before")
    @classmethod
    def field_follows_specialism(cls, data):
        # Older stored judgments (and a reply that leaves it out) have no in_field: read it as relevant.
        if isinstance(data, dict):
            data = {**data}
            if data.get("relevant") is True or data.get("in_field") is None:
                data["in_field"] = bool(data.get("relevant")) if data.get("relevant") is not None else data.get("in_field")
        return data


class RelevanceOutput(Contract):
    jobs: list[JobRelevance] = Field(max_length=100)


def check_relevance(jobs, employment_count):
    """Every employment entry judged exactly once; anything else is not trusted."""
    if sorted(item.job for item in jobs) != list(range(1, employment_count + 1)):
        raise ValueError("Relevance must cover each job once")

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
    # Set when the vacancy has levels or a minimum years: each job is then judged relevant or not, so only
    # relevant experience places the level. Older snapshots have none.
    relevance_role: RelevanceRole | None = None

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
    # One entry per employment fact when the relevance step ran and passed; None otherwise (older results,
    # vacancies without levels or a minimum years, or a failed relevance call), so total years are used.
    experience_relevance: list[JobRelevance] | None = Field(default=None, max_length=100)
    model_calls: int = Field(gt=0)
    superseded_at_completion: bool = False

    @model_validator(mode="after")
    def supported(self):
        validate_support(self.evidence, self.segments)
        if self.experience_relevance is not None:
            check_relevance(self.experience_relevance, len(self.evidence.employment))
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


def _year_written(month, text):
    """The month's year appears in its date text, in full or as two digits ("08/22")."""
    year = month[:4]
    return bool(re.search(rf"(?<!\d)({year}|{year[2:]})(?!\d)", text))


def ground_months(evidence):
    """Keep a model-read start_month/end_month only when the date text it came from is quoted in that job's
    citations, names more than a year, and (for a calendar month) shows its year. Otherwise the month is
    dropped, never guessed; years are then counted from the date text by the older rules, or not at all.
    Returns the evidence and how many months were dropped."""
    jobs, dropped = [], 0
    for job in evidence.employment:
        quoted = " ".join(name_key(c.quote) for c in job.citations)
        update = {}
        for month_field, text_field in (("start_month", "start_date"), ("end_month", "end_date")):
            month, text = getattr(job, month_field), getattr(job, text_field)
            if month is None:
                continue
            key = name_key(text or "")
            year_only = bool(re.fullmatch(r"\W*\d{4}\W*", key))
            # "present" comes from wording such as "Present", "kini" or "to date", never from a dated end.
            wrong = bool(re.search(r"(?<!\d)(19|20)\d{2}(?!\d)", key)) if month == "present" else year_only or not _year_written(month, key)
            if not key or key not in quoted or wrong:
                update[month_field] = None
                dropped += 1
        jobs.append(job.model_copy(update=update) if update else job)
    return evidence.model_copy(update={"employment": jobs}), dropped


class SourceSupportError(ValueError):
    """A static reason and code-owned field location; no resume values."""
    def __init__(self, reason, path):
        super().__init__(reason)
        self.path = path


FACT_KINDS = {"skills": Skill, "employment": Employment, "projects": Project, "education": Education}
_JOB_TYPES = {"fulltime": "full_time", "parttime": "part_time", "intern": "internship", "industrial_training": "internship",
              "contractor": "contract", "freelancer": "freelance", "self_employed": "freelance"}
_PRESENT = {"present", "current", "now", "ongoing", "today", "till_date", "to_date"}


def _limit(model, name):
    return next((m.max_length for m in model.model_fields[name].metadata if getattr(m, "max_length", None)), None)


def _tidy_text(value, limit):
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value:
        return None
    return value[: limit - 1].rstrip() + "…" if limit and len(value) > limit else value


def _tidy_month(value, end=False):
    """'2022-8' as '2022-08', 'Present' as 'present'; anything else unreadable is left out (ground_months
    drops a month its dates do not support anyway)."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace(" ", "_")
    if end and text in _PRESENT:
        return "present"
    match = re.fullmatch(r"((?:19|20)\d{2})[-/.](\d{1,2})", value.strip())
    if match and 1 <= int(match.group(2)) <= 12:
        text = f"{match.group(1)}-{int(match.group(2)):02d}"
    return text if re.fullmatch(MONTH, text) else None


def _tidy_citation(item):
    if not isinstance(item, dict):
        return None
    key = item.get("segment_key")
    match = re.fullmatch(r"[sS]0*(\d{1,6})", key.strip()) if isinstance(key, str) else None
    citation = {"segment_key": f"s{int(match.group(1)):06d}" if match else key, "quote": item.get("quote")}
    try:
        return Citation.model_validate(citation).model_dump()
    except ValueError:
        return None


def _tidy_fact(model, item):
    fact = {}
    for name in model.model_fields:
        if name not in item or name == "citations":
            continue
        value = item[name]
        if name == "employment_type":
            value = re.sub(r"[\s\-]+", "_", value.strip().lower()) if isinstance(value, str) else None
            value = _JOB_TYPES.get(value, value)
            value = value if value in ("full_time", "part_time", "internship", "contract", "freelance") else None
        elif name in ("start_month", "end_month"):
            value = _tidy_month(value, end=name == "end_month")
        elif name == "technologies":
            value = [t for t in (_tidy_text(v, 200) for v in value) if isinstance(t, str)][:50] if isinstance(value, list) else []
        else:
            value = _tidy_text(value, _limit(model, name))
        fact[name] = value
    citations = item.get("citations") if isinstance(item.get("citations"), list) else []
    fact["citations"] = list({(c["segment_key"], c["quote"]): c for c in map(_tidy_citation, citations) if c}.values())[:20]
    return fact


def salvage_extraction(data):
    """Read an extraction reply item by item: an unknown key is ignored, a month or job type in another spelling
    is normalised, a too-long text is shortened, and a fact that still does not fit (no citation, no content, a
    repeat) is dropped on its own, as is an identity claim, instead of failing the whole resume. Facts are never
    added or changed in meaning; drop_unsupported and validate_support still check every quotation. Returns the
    cleaned reply and how many facts were dropped; a reply whose every fact was dropped fails."""
    # A reply with no fact list at all is not an extraction; it is left for validation to reject.
    if not isinstance(data, dict) or not any(isinstance(data.get(kind), list) for kind in FACT_KINDS):
        return data, 0
    cleaned, dropped = {}, 0
    for kind, model in FACT_KINDS.items():
        items = data.get(kind) if isinstance(data.get(kind), list) else []
        kept, seen = [], set()
        for item in items:
            fact = _tidy_fact(model, item) if isinstance(item, dict) else None
            content = {k: v for k, v in (fact or {}).items() if k != "citations" and v not in (None, [], "")}
            identity = str(sorted(content.items()))
            try:
                if not content or identity in seen:
                    raise ValueError("empty or repeated fact")
                model.model_validate(fact)
            except ValueError:
                dropped += 1
                continue
            seen.add(identity)
            kept.append(fact)
        cleaned[kind] = kept[:100]
        dropped += max(0, len(kept) - 100)
    if dropped and not any(cleaned[kind] for kind in FACT_KINDS):
        raise ValueError("No usable facts")
    for name, model in (("candidate_name", NameClaim), ("candidate_email", ContactClaim), ("candidate_phone", ContactClaim)):
        claim = data.get(name)
        if isinstance(claim, dict):
            claim = {**{k: claim.get(k) for k in model.model_fields if k != "citation"}, "citation": _tidy_citation(claim.get("citation"))}
            try:
                cleaned[name] = model.model_validate(claim).model_dump()
            except ValueError:
                pass
    return cleaned, dropped


def drop_unsupported(evidence, segments):
    """Remove citations whose quotation is not in its cited segment, then facts left with no citation.

    One misquoted line should not discard a whole resume, and an unverified quotation is never kept.
    Returns the cleaned evidence, the number of facts removed and the number of facts returned.
    """
    sources = {s.key: normal(s.text) for s in segments}
    def supported(ref):
        quote = normal(ref.quote)
        return bool(quote) and quote in sources.get(ref.segment_key, "")
    kept, removed, total = {}, 0, 0
    for kind in ("skills", "employment", "projects", "education"):
        facts = []
        for fact in getattr(evidence, kind):
            total += 1
            good = [ref for ref in fact.citations if supported(ref)]
            if good:
                facts.append(fact.model_copy(update={"citations": good}))
            else:
                removed += 1
        kept[kind] = facts
    return evidence.model_copy(update=kept), removed, total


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
