"""Recommendations are private proposals; decisions are separately confirmed by staff."""
from typing import Annotated, Literal

from pydantic import BeforeValidator, ConfigDict, Field, field_validator

from app.schemas.model_output import ModelId, clip, label

from app.schemas.vacancy import Input, RoleBriefInput
from app.schemas.matching import (
    MatchingSnapshot,
    Citation,
    MatchingOutput,
    fact_quote,
    resolve_citation,
    source_quotation,
    validate_support,
    verified_fact_quotation,
)

Category = Literal[
    "priority_review",
    "standard_review",
    "lower_match",
    "requirement_check",
    "processing_issue",
]
CATEGORIES = (
    "priority_review",
    "standard_review",
    "lower_match",
    "requirement_check",
    "processing_issue",
)


# Models sometimes add an unrequested key to a strength or gap. It is dropped rather than failing
# the whole recommendation; the prompt schema still forbids extra keys and every known field is checked.
LENIENT = ConfigDict(extra="ignore", str_strip_whitespace=True, json_schema_extra={"additionalProperties": False})


class Strength(Input):
    model_config = LENIENT
    # Short staff-facing label for the strength (not a criterion name); older results have none.
    title: Annotated[str | None, clip(80)] = Field(default=None, min_length=1, max_length=80)
    explanation: Annotated[str, clip(2000)] = Field(min_length=1, max_length=2000)

    @field_validator("title")
    @classmethod
    def plain_title(cls, value):
        """Titles are plain labels: no Markdown emphasis or trailing full stop."""
        if value is None:
            return None
        return value.replace("**", "").replace("__", "").strip().rstrip(".").strip() or None
    citations: list[Citation] = Field(min_length=1, max_length=20)


class Gap(Input):
    model_config = LENIENT
    criterion_id: Annotated[int, ModelId] = Field(gt=0, strict=True)
    significance: Literal["minor", "moderate", "significant", "uncertain"]
    explanation: Annotated[str, clip(2000)] = Field(min_length=1, max_length=2000)

    @field_validator("significance", mode="before")
    @classmethod
    def plain_significance(cls, value):
        """'Significant', 'high' or 'major' are read as the scale's own words; any other word is 'uncertain'."""
        value = label(value)
        if not isinstance(value, str):
            return value
        value = {"high": "significant", "major": "significant", "critical": "significant", "medium": "moderate",
                 "low": "minor"}.get(value, value)
        return value if value in {"minor", "moderate", "significant", "uncertain"} else "uncertain"


class Recommendation(Input):
    model_config = LENIENT
    category: Annotated[Category, BeforeValidator(label)]
    rationale: Annotated[str, clip(4000)] = Field(min_length=1, max_length=4000)
    strengths: list[Strength] = Field(max_length=50)
    gaps: list[Gap] = Field(max_length=50)
    lower_match_basis: list[Annotated[int, ModelId]] = Field(default_factory=list, max_length=50)
    # Every recommendation goes to a person; the model cannot opt out, so whatever it sends is read as True.
    human_review_required: Annotated[Literal[True], BeforeValidator(lambda value: True)] = True

    @field_validator("strengths", mode="before")
    @classmethod
    def cited_strengths(cls, value):
        """A strength with no citation is dropped here; ground_strength_quotes then checks the cited ones."""
        if not isinstance(value, list):
            return value
        return [item for item in value if not isinstance(item, dict) or item.get("citations")][:50]

    @field_validator("gaps", mode="before")
    @classmethod
    def bounded_gaps(cls, value):
        return value[:50] if isinstance(value, list) else value


class RecommendationRequest(Input):
    screening_result_id: int = Field(gt=0, strict=True)


class LevelRequest(Input):
    """Staff choose which level of a multi-level vacancy an application is scored against."""
    level: Literal["intern", "junior", "senior", "lead", "manager"]


class RecommendationSnapshot(MatchingSnapshot):
    technical_issue: bool = False
    screening_result_id: int = Field(gt=0, strict=True)
    role_context: RoleBriefInput
    calculation: dict
    eligibility: dict
    eligibility_submission_id: int | None = Field(default=None, gt=0, strict=True)


class RecommendationResult(Input):
    output: Recommendation
    model_calls: int = Field(ge=0, le=3, strict=True)


class ReviewContext(Input):
    processing_issue: bool
    screening_result_id: int | None
    document_id: int | None
    document_version: int | None
    eligibility: dict


class DecisionRequest(Input):
    review_context: ReviewContext
    recommendation_id: int | None = Field(default=None, gt=0, strict=True)
    outcome: Literal["shortlist", "hold", "reject"]
    remark: str | None = Field(default=None, max_length=4000)

    @field_validator("remark")
    @classmethod
    def empty_remark(cls, value):
        return value or None

    confirmed: Literal[True]


def supported_basis(output, snapshot):
    """Keep only lower_match_basis IDs the saved ratings support (assessed, rated at or below 1).
    Models occasionally add a mid-rated criterion; validation still fails if none remain."""
    if output.category != "lower_match":
        return []
    criteria = {c["criterion_id"]: c for c in snapshot.calculation["criteria"]}
    return list(dict.fromkeys(i for i in output.lower_match_basis
        if i in criteria and criteria[i]["state"] == "assessed" and criteria[i]["rating"] <= 1))


_fact_quote = fact_quote


def ground_strength_quotes(output, snapshot):
    """Keep every strength whose citations point at real resume evidence, with quotes that are really on it.

    A quote not found in the resume (for example the model's tidied wording) is replaced with the cited
    fact's own extraction-verified quotation, so the strength stays and HR only ever sees resume text.
    A citation to a fact or source the snapshot does not have, or to a source the fact was not extracted
    from, is removed; a strength left with no citation goes. When every strength goes, the evidence was
    invented and the reply fails. Returns the number of quotes replaced, citations removed and strengths removed.
    """
    facts = {f.evidence_id: f for f in snapshot.evidence}
    sources = {s.source_id: s for s in snapshot.sources}
    replaced = removed = 0
    kept = []
    for strength in output.strengths:
        citations, seen = [], set()
        for cite in strength.citations:
            fact, source = facts.get(cite.evidence_id), sources.get(cite.source_id)
            if fact is None or source is None or not any(c.get("source_id") == cite.source_id for c in fact.citations):
                removed += 1
                continue
            try:
                source_quotation(cite.quote, source.text)
            except ValueError:
                if verified_fact_quotation(cite.quote, fact, source) is None:
                    real = _fact_quote(cite.quote, fact, source)
                    if real is None:
                        removed += 1
                        continue
                    cite.quote = real
                    replaced += 1
            key = (cite.evidence_id, cite.source_id, cite.quote)
            if key not in seen:
                seen.add(key)
                citations.append(cite)
        if citations:
            strength.citations = citations
            kept.append(strength)
    dropped = len(output.strengths) - len(kept)
    if output.strengths and not kept:
        raise ValueError("unsupported_quotation")
    output.strengths = kept
    return replaced, removed, dropped


def settle_recommendation(output, snapshot):
    """Settle what the backend already knows before validate_recommendation judges the reply, so a known answer
    never fails it: unanswered or unmet mandatory requirements always make it a requirement check; a requirement
    check with every requirement met, a processing issue (only the backend reports those) or a lower match no
    low-rated criterion supports becomes a standard review; gaps for unknown criteria and repeats are dropped.
    Returns what changed, for logs; the rationale and strengths are kept as written."""
    changed = []
    criteria = {c["criterion_id"] for c in snapshot.calculation["criteria"]}
    gaps, seen = [], set()
    for gap in output.gaps:
        if gap.criterion_id in criteria and gap.criterion_id not in seen:
            seen.add(gap.criterion_id)
            gaps.append(gap)
    if len(gaps) != len(output.gaps):
        changed.append("gaps_dropped")
        output.gaps = gaps
    unmet = snapshot.eligibility["current"]["state"] in {"unknown", "not_met"}
    settled = ("requirement_check" if unmet
        else "standard_review" if output.category in {"requirement_check", "processing_issue"}
        or (output.category == "lower_match" and not output.lower_match_basis)
        else output.category)
    if settled != output.category:
        changed.append(f"category_{output.category}_to_{settled}")
        output.category = settled
    if output.category != "lower_match" and output.lower_match_basis:
        output.lower_match_basis = []
    return changed


def validate_recommendation(output, snapshot):
    criteria = {c["criterion_id"]: c for c in snapshot.calculation["criteria"]}
    gaps = [g.criterion_id for g in output.gaps]

    if len(gaps) != len(set(gaps)) or not set(gaps) <= set(criteria):
        raise ValueError("invalid_gap_coverage")

    ratings = [
        {
            "criterion_id": c.criterion_id,
            "state": "assessed",
            "rating": 0,
            "explanation": "Reference validation",
            "citations": [],
        }
        for c in snapshot.criteria
    ]
    citations = [c for strength in output.strengths for c in strength.citations]
    ratings[0]["citations"] = list(
        {
            (c.evidence_id, c.source_id, c.quote): c.model_dump()
            for c in citations
        }.values()
    )
    validate_support(MatchingOutput.model_validate({"criteria": ratings}), snapshot)

    if output.category == "processing_issue":
        raise ValueError("technical_category_is_backend_owned")

    if (
        snapshot.eligibility["current"]["state"] in {"unknown", "not_met"}
        and output.category != "requirement_check"
    ):
        raise ValueError("mandatory_requirement_precedence")

    if (
        snapshot.eligibility["current"]["state"] not in {"unknown", "not_met"}
        and output.category == "requirement_check"
    ):
        raise ValueError("unsupported_requirement_check")

    if output.category == "lower_match":
        if (
            not output.lower_match_basis
            or len(set(output.lower_match_basis)) != len(output.lower_match_basis)
        ):
            raise ValueError("lower_match_needs_supported_basis")

        if not all(
            i in criteria
            and criteria[i]["state"] == "assessed"
            and criteria[i]["rating"] <= 1
            for i in output.lower_match_basis
        ):
            raise ValueError("lower_match_basis_must_be_low_rated")
    elif output.lower_match_basis:
        raise ValueError("unexpected_lower_match_basis")

    return output
