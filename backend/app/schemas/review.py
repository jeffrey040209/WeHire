"""Recommendations are private proposals; decisions are separately confirmed by staff."""
from typing import Literal

from pydantic import ConfigDict, Field, field_validator

from app.schemas.vacancy import Input, RoleBriefInput
from app.schemas.matching import (
    MatchingSnapshot,
    Citation,
    MatchingOutput,
    validate_support,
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
    title: str | None = Field(default=None, min_length=1, max_length=80)
    explanation: str = Field(min_length=1, max_length=2000)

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
    criterion_id: int = Field(gt=0, strict=True)
    significance: Literal["minor", "moderate", "significant", "uncertain"]
    explanation: str = Field(min_length=1, max_length=2000)


class Recommendation(Input):
    category: Category
    rationale: str = Field(min_length=1, max_length=4000)
    strengths: list[Strength] = Field(max_length=50)
    gaps: list[Gap] = Field(max_length=50)
    lower_match_basis: list[int] = Field(default_factory=list, max_length=50)
    human_review_required: Literal[True]


class RecommendationRequest(Input):
    screening_result_id: int = Field(gt=0, strict=True)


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
