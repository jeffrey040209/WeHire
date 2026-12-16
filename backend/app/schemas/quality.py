"""Quality validation contracts: deterministic input checks plus one bounded LLM review.

The model only reports issues. The backend derives the verdict and any bounded rerun, so
the model cannot approve, reject or loop the pipeline by itself.
"""
from typing import Literal
from pydantic import Field, field_validator
from app.schemas.vacancy import Input
from app.schemas.matching import Citation, MatchingOutput, validate_support
from app.schemas.review import RecommendationSnapshot, Recommendation

IssueKind = Literal[
    "answer_contradiction",          # candidate answer vs resume evidence
    "unsupported_claim",             # explanation/rationale states something the evidence does not show
    "rating_inconsistency",          # rating does not fit its anchor, evidence or role level
    "recommendation_inconsistency",  # category/gaps contradict the ratings or role expectations
    "version_mismatch",              # deterministic only: configuration/resume/eligibility drift
]
Severity = Literal["warning", "critical"]
Verdict = Literal["passed", "warnings", "manual_review"]
RerunTarget = Literal["matching", "recommendation"]
MODEL_KINDS = {"answer_contradiction", "unsupported_claim", "rating_inconsistency", "recommendation_inconsistency"}


class QualityIssue(Input):
    kind: IssueKind
    severity: Severity
    rule_id: int | None = Field(default=None, gt=0, strict=True)
    criterion_id: int | None = Field(default=None, gt=0, strict=True)
    summary: str = Field(min_length=1, max_length=1000)
    citations: list[Citation] = Field(default_factory=list, max_length=10)

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, value):
        # Accept a single misplaced comma on a known label without inferring severity.
        if isinstance(value, str) and value in ("warning,", "critical,"):
            return value[:-1]
        return value


class QualityOutput(Input):
    issues: list[QualityIssue] = Field(max_length=30)


class QualityRequest(Input):
    recommendation_id: int = Field(gt=0, strict=True)


class QualitySnapshot(RecommendationSnapshot):
    recommendation_id: int = Field(gt=0, strict=True)
    recommendation: Recommendation
    checks: list[QualityIssue] = Field(default_factory=list, max_length=20)
    round: int = Field(default=0, ge=0, le=1, strict=True)
    allow_rerun: bool = False
    today: str = Field(min_length=10, max_length=10)


class QualityResult(Input):
    output: QualityOutput
    model_calls: int = Field(ge=0, le=3, strict=True)


def validate_quality(output, snapshot):
    """Reject issues that reference unknown rules/criteria or unsupported quotations."""
    rules = {r["rule_id"] for r in snapshot.eligibility.get("current", {}).get("rules", [])}
    criteria = {c.criterion_id for c in snapshot.criteria}
    for issue in output.issues:
        if issue.kind not in MODEL_KINDS:
            raise ValueError("backend_owned_issue_kind")
        if issue.rule_id is not None and issue.rule_id not in rules:
            raise ValueError("unknown_rule_id")
        if issue.criterion_id is not None and issue.criterion_id not in criteria:
            raise ValueError("unknown_criterion_id")
        if issue.kind == "answer_contradiction" and (issue.rule_id is None or not issue.citations):
            raise ValueError("contradiction_needs_rule_and_citations")
        if issue.kind == "rating_inconsistency" and issue.criterion_id is None:
            raise ValueError("rating_issue_needs_criterion")
    # Reuse the matching citation checks: every quote must be an exact authorised source quotation.
    cites = list({(c.evidence_id, c.source_id, c.quote): c.model_dump() for i in output.issues for c in i.citations}.values())
    ratings = [{"criterion_id": c.criterion_id, "state": "assessed", "rating": 0,
                "explanation": "Reference validation", "citations": []} for c in snapshot.criteria]
    ratings[0]["citations"] = cites
    validate_support(MatchingOutput.model_validate({"criteria": ratings}), snapshot)
    return output


def verdict(issues):
    if any(i["severity"] == "critical" for i in issues):
        return "manual_review"
    return "warnings" if issues else "passed"


def rerun_target(issues, snapshot):
    """One bounded rerun for fixable model errors; candidate contradictions and drift go to HR."""
    if not snapshot.allow_rerun or any(i["kind"] == "version_mismatch" for i in issues):
        return None
    critical = [i for i in issues if i["severity"] == "critical"]
    if any(i["kind"] in {"rating_inconsistency", "unsupported_claim"} and i["criterion_id"] for i in critical):
        return "matching"
    if any(i["kind"] in {"recommendation_inconsistency", "unsupported_claim"} for i in critical):
        return "recommendation"
    return None


def contradicted(row):
    """Candidate answers contradicted by the resume always go back to HR as a requirement check."""
    return bool(row and any(i["kind"] == "answer_contradiction" and i["severity"] == "critical" for i in row.data["issues"]))
