"""Strict matching contracts; model output never supplies calculated points."""
from app.schemas.stored_ai import RetiredRepairCompatibility
import logging
import re
import unicodedata
from decimal import Decimal
from typing import Literal
from pydantic import Field, field_serializer, field_validator, model_validator
from app.schemas.vacancy import Input, CriterionInput

logger = logging.getLogger(__name__)

class MatchCriterion(CriterionInput):
    criterion_id: int = Field(gt=0, strict=True)

class MatchSource(Input):
    source_id: int = Field(gt=0, strict=True)
    segment_key: str = Field(min_length=1, max_length=7)
    location: str = Field(min_length=1, max_length=1000)
    text: str = Field(min_length=1, max_length=200000)

class Fact(Input):
    evidence_id: int = Field(gt=0, strict=True)
    category: Literal["skills", "employment", "projects", "education"]
    fields: dict
    citations: list[dict]

class Citation(Input):
    evidence_id: int = Field(gt=0, strict=True)
    source_id: int = Field(gt=0, strict=True)
    quote: str = Field(min_length=1, max_length=4000)

class Rating(Input):
    """Every criterion is rated 0-4 in half steps. Whole ratings match one approved anchor; a half
    rating (x.5) fully meets anchor x with evidence for part of anchor x+1. A 0 means the evidence
    does not demonstrate the anchor (including no relevant evidence); anything above 0 must cite the
    supporting evidence. Older stored results may still contain state "unknown"; new model output is
    always assessed."""
    criterion_id: int = Field(gt=0, strict=True)
    state: Literal["assessed"] = "assessed"
    rating: float = Field(ge=0, le=4, multiple_of=0.5, strict=True)
    explanation: str = Field(min_length=1, max_length=4000)
    citations: list[Citation] = Field(default_factory=list, max_length=50)

    @field_validator("citations", mode="before")
    @classmethod
    def discard_blank_citation_keys(cls, value):
        if not isinstance(value, list):
            return value
        # Ignore stray unnamed properties while validating all named fields normally.
        return [
            {key: item for key, item in citation.items() if not isinstance(key, str) or key.strip()}
            if isinstance(citation, dict) else citation
            for citation in value
        ]

    @field_serializer("rating")
    def whole_rating(self, value):
        # Whole ratings stay integers (3, not 3.0), exactly as results stored before half steps.
        return int(value) if value.is_integer() else value

    @model_validator(mode="after")
    def resolved(self):
        if self.rating > 0 and not self.citations:
            raise ValueError("rating_requires_citations")
        keys=[(c.evidence_id,c.source_id,c.quote) for c in self.citations]
        if len(keys)!=len(set(keys)):raise ValueError("duplicate_citation")
        return self

class MatchingOutput(Input):
    criteria: list[Rating] = Field(min_length=1, max_length=50)

class MatchingRequest(Input):
    extraction_id: int = Field(gt=0, strict=True)

class MatchingSnapshot(Input, RetiredRepairCompatibility):
    application_id: int = Field(gt=0, strict=True)
    document_id: int = Field(gt=0, strict=True)
    document_version: int = Field(gt=0, strict=True)
    extraction_id: int = Field(gt=0, strict=True)
    configuration_id: int = Field(gt=0, strict=True)
    source_revision: int = Field(gt=0, strict=True)
    criteria: list[MatchCriterion] = Field(min_length=1, max_length=50)
    evidence: list[Fact] = Field(max_length=10000)
    sources: list[MatchSource] = Field(max_length=1000)
    # Role level for judging depth; defaults keep snapshots saved before these fields valid.
    seniority: str = Field(default="", max_length=20)
    min_experience_years: int | None = Field(default=None, ge=0, le=50)
    # Multi-level vacancies: every level's years range, the level scored here (its criteria only), how it
    # was chosen and the candidate's counted years. Empty for single-level vacancies and older snapshots.
    levels: list[dict] = Field(default_factory=list, max_length=5)
    level: str = Field(default="", max_length=16)
    level_source: Literal["", "experience", "staff"] = ""
    experience_years: float | None = Field(default=None, ge=0, le=100)
    # Dated internships inside experience_years (title, employer, period, months), shown to staff.
    internships: list[dict] = Field(default_factory=list, max_length=10)
    # When each job was judged against the vacancy: years from relevant jobs only (they place the level and
    # check the minimum years) and every job with its months, relevance and reason, shown to staff.
    # None / empty for older snapshots and failed judgments, which use experience_years.
    relevant_years: float | None = Field(default=None, ge=0, le=100)
    experience_jobs: list[dict] = Field(default_factory=list, max_length=30)
    # Staff-set minimum years and CGPA checked against the resume by rules (check, requirement, state,
    # found), shown to HR instead of asking the candidate. Empty when neither is set and for older snapshots.
    resume_checks: list[dict] = Field(default_factory=list, max_length=4)
    # Critical quality-validation notes for one bounded rerun; empty for normal runs.
    quality_feedback: list[str] = Field(default_factory=list, max_length=10)
    provider: Literal["alibaba"] = "alibaba"
    model: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout_seconds: int = Field(ge=1, le=300, strict=True)


    @model_validator(mode="after")
    def valid_inputs(self):
        for rows,key in [(self.criteria,"criterion_id"),(self.evidence,"evidence_id"),(self.sources,"source_id")]:
            ids=[getattr(row,key) for row in rows]
            if len(ids)!=len(set(ids)):raise ValueError("duplicate_input_ids")
        if sum((c.weight for c in self.criteria),Decimal(0))!=Decimal(100):
            raise ValueError("invalid_scorecard_weights")
        if any({a.rating for a in c.anchors}!=set(range(5)) for c in self.criteria):
            raise ValueError("incomplete_anchors")
        if sum(len(s.text) for s in self.sources)>200000:raise ValueError("source_limit")
        return self

class MatchingResult(Input):
    output: MatchingOutput
    model_calls: int = Field(ge=1, le=3, strict=True)



# Typographic variants a model routinely normalises when copying: dash glyphs, curly quotes,
# and list bullets sitting in whitespace. Each maps to a class matching only its own variants.
_DASHES = "-‐‑‒–—−"
_SINGLE_QUOTES = "'‘’ʼ"
_DOUBLE_QUOTES = '"“”'
_BULLETS = "•·▪◦‣●"
_GLYPHS = {c: f"[{re.escape(group)}]" for group in (_DASHES, _SINGLE_QUOTES, _DOUBLE_QUOTES) for c in group}
_GAP = rf"(?:(?:\s|[{_BULLETS}])*\s(?:\s|[{_BULLETS}])*|[{_BULLETS}])"


def source_quotation(quote, text):
    """Resolve layout-only differences back to a literal source span. No fuzzy/text rewriting.

    Spaces, tabs, line breaks and nonbreaking spaces are interchangeable ONLY where both
    strings have whitespace; a list bullet in the source may sit inside that whitespace.
    Dash glyphs (- – —) and straight/curly quotes are interchangeable with each other.
    Words, case, hyphen-versus-space, other punctuation and ordering stay exact.
    """
    quote = quote.strip()
    if not quote:
        raise ValueError("unsupported_quotation")
    if quote in text:
        return quote
    pattern = "".join(_GAP if part.isspace() else "".join(_GLYPHS.get(c) or re.escape(c) for c in part)
        for part in re.split(r"(\s+)", quote) if part)
    match = re.search(pattern, text)
    if match is None or len(match.group(0)) > 4000:
        raise ValueError("unsupported_quotation")
    return match.group(0)


def _resolves(quote, text):
    try:
        source_quotation(quote, text)
        return True
    except ValueError:
        return False


def _squash(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())


def _fields_text(fact):
    return " ".join(v for value in fact.fields.values()
        for v in (value if isinstance(value, list) else [value]) if isinstance(v, str))


def quotation_miss(quote, source, sources, fact):
    """Why a quote failed, as counts and flags only: never the quote or any resume text."""
    words = quote.split()
    leading = next((n for n in range(len(words), 0, -1) if _resolves(" ".join(words[:n]), source.text)), 0)
    letters = lambda v: re.sub(r"[^0-9a-z]+", "", _squash(v))
    return {
        "words": len(words),
        "leading_words_found": leading,
        "in_other_source": any(_resolves(quote, s.text) for s in sources.values() if s is not source),
        "differs_only_by_case_or_unicode": _squash(quote) in _squash(source.text),
        "differs_only_by_punctuation": bool(letters(quote)) and letters(quote) in letters(source.text),
        "in_extracted_fields": _squash(quote) in _squash(_fields_text(fact)),
    }


def verified_fact_quotation(quote, fact, source):
    """Fallback for a quote copied from the cited fact's tidied fields instead of the source.

    Accepted only when the quote appears in that same fact's fields; the result is then the
    fact's own extraction-verified citation for this source (the one sharing the most words),
    re-resolved as a literal source span. Nothing the model wrote is persisted.
    """
    if not _squash(quote) or _squash(quote) not in _squash(_fields_text(fact)):
        return None
    words = set(_squash(quote).split())
    best = None
    for candidate in fact.citations:
        if candidate.get("source_id") != source.source_id or not isinstance(candidate.get("quote"), str):
            continue
        try:
            literal = source_quotation(candidate["quote"], source.text)
        except ValueError:
            continue
        shared = len(words & set(_squash(literal).split()))
        if shared and (best is None or shared > best[0]):
            best = (shared, literal)
    return best[1] if best else None


def validate_support(output,snapshot):
    ids=[r.criterion_id for r in output.criteria]
    if len(ids)!=len(set(ids)):raise ValueError("duplicate_criterion_id")
    if set(ids)!={c.criterion_id for c in snapshot.criteria}:raise ValueError("criterion_coverage")
    facts={f.evidence_id:f for f in snapshot.evidence}
    sources={s.source_id:s for s in snapshot.sources}
    resolved = []
    for rating in output.criteria:
        seen = set()
        kept = []
        for cite in rating.citations:
            fact=facts.get(cite.evidence_id);source=sources.get(cite.source_id)
            if fact is None or source is None:raise ValueError("unauthorised_citation")
            if not any(c.get("source_id")==cite.source_id for c in fact.citations):
                raise ValueError("evidence_source_mismatch")
            fallback = False
            try:
                literal = source_quotation(cite.quote, source.text)
            except ValueError:
                literal = verified_fact_quotation(cite.quote, fact, source)
                fallback = True
                if literal is None:
                    logger.warning("Unsupported matching quotation: criterion_id=%s evidence_id=%s source_id=%s %s",
                        rating.criterion_id, cite.evidence_id, cite.source_id,
                        quotation_miss(cite.quote, source, sources, fact))
                    raise
                logger.info("Matching quotation taken from the fact's verified citation: criterion_id=%s evidence_id=%s source_id=%s",
                    rating.criterion_id, cite.evidence_id, cite.source_id)
            identity = (cite.evidence_id, cite.source_id, literal)
            if identity in seen:
                # Two tidied quotes can fall back to the same verified citation: keep one.
                if fallback: continue
                raise ValueError("duplicate_citation")
            seen.add(identity)
            kept.append(cite)
            resolved.append((cite, literal))
        rating.citations = kept
    # Persist the actual source spelling/layout, not a model-normalized rendering.
    for cite, literal in resolved:
        cite.quote = literal
    return output
