"""One bounded recommendation model task, using the shared LangChain provider and recorder."""

import json
import logging
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, retry_once
from app.prompts.recommendation import (
    SYSTEM_PROMPT,
    PROMPT,
    DEFINITIONS,
)
from app.prompts.rendering import render_prompt
from app.agents.matching import level_context
from app.schemas.review import (
    Recommendation,
    RecommendationResult,
    ground_strength_quotes,
    settle_recommendation,
    supported_basis,
    validate_recommendation,
)

logger = logging.getLogger(__name__)
SAFE_FIELDS = {
    "category",
    "rationale",
    "strengths",
    "gaps",
    "significance",
    "lower_match_basis",
    "human_review_required",
    "criteria",
    "criterion_id",
    "state",
    "rating",
    "explanation",
    "citations",
    "evidence_id",
    "source_id",
    "quote",
}
SAFE_ERRORS = {
    "invalid_gap_coverage",
    "technical_category_is_backend_owned",
    "mandatory_requirement_precedence",
    "unsupported_requirement_check",
    "lower_match_needs_supported_basis",
    "lower_match_basis_must_be_low_rated",
    "unexpected_lower_match_basis",
    "duplicate_criterion_id",
    "criterion_coverage",
    "unauthorised_citation",
    "evidence_source_mismatch",
    "unsupported_quotation",
}


def safe_feedback(error):
    if isinstance(error, ValidationError):
        return [
            {
                "type": e["type"],
                "path": [
                    p if isinstance(p, int) or p in SAFE_FIELDS else "unknown_field"
                    for p in e["loc"]
                ],
            }
            for e in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:20]
        ]
    return [
        {"type": str(error) if str(error) in SAFE_ERRORS else "invalid_model_output"}
    ]


def without_notes(eligibility):
    """Mandatory answers without candidates' free-text notes. Notes are for HR to read; the recommendation
    uses the Yes / No / Need to discuss outcomes only, and keeps candidate free text out of the prompt."""
    def clean(rule):
        return {**rule, "questions": [{k: v for k, v in q.items() if k != "note"} for q in rule.get("questions", [])]}
    if not isinstance(eligibility, dict) or not isinstance(eligibility.get("current"), dict):
        return eligibility
    current = eligibility["current"]
    return {**eligibility, "current": {**current, "rules": [clean(r) for r in current.get("rules", [])]}}


def run(context, snapshot, *, provider=None):
    if snapshot.technical_issue:
        return RecommendationResult(
            output=Recommendation(
                category="processing_issue",
                rationale="Technical or superseded screening inputs require attention; no suitability judgement.",
                strengths=[],
                gaps=[],
                human_review_required=True,
            ),
            model_calls=0,
        ).model_dump(mode="json")
    provider = provider or AlibabaProvider()
    content = render_prompt(
        PROMPT,
        role_context=snapshot.role_context.model_dump(),
        level_context=level_context(snapshot),
        criteria=[c.model_dump(mode="json") for c in snapshot.criteria],
        calculation=snapshot.calculation,
        evidence=[e.model_dump() for e in snapshot.evidence],
        sources=[s.model_dump() for s in snapshot.sources],
        eligibility=without_notes(snapshot.eligibility),
        categories=DEFINITIONS,
        output_schema=Recommendation.model_json_schema(),
        quality_feedback=snapshot.quality_feedback or "none",
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content},
    ]
    def parse(raw):
        output = Recommendation.model_validate_json(raw)
        # Drop basis IDs the saved ratings do not support instead of rejecting a sound category.
        basis = supported_basis(output, snapshot)
        if dropped := [i for i in output.lower_match_basis if i not in basis]:
            logger.info("Recommendation basis trimmed: configuration_id=%s category=%s dropped=%s",
                snapshot.configuration_id, output.category, dropped)
        output.lower_match_basis = basis
        # A strength quote not in the resume gets the cited fact's real quote; the strength is kept.
        replaced, removed, strengths = ground_strength_quotes(output, snapshot)
        if replaced or removed:
            logger.info("Strength quotes grounded: configuration_id=%s replaced=%s citations_removed=%s strengths_removed=%s",
                snapshot.configuration_id, replaced, removed, strengths)
        if settled := settle_recommendation(output, snapshot):
            logger.info("Recommendation settled: configuration_id=%s changes=%s", snapshot.configuration_id, settled)
        validate_recommendation(output, snapshot)
        output.gaps = [gap for gap in output.gaps if gap.significance in {"moderate", "significant"}]
        return output

    def log(number, issues):
        logger.warning("Recommendation validation rejected: configuration_id=%s call=%s issues=%s",
            snapshot.configuration_id, number, json.dumps(issues))

    output, calls = retry_once(context, snapshot, messages, parse, provider=provider, agent_name="recommendation",
        purpose="recommendation", feedback=safe_feedback, log=log)
    return RecommendationResult(output=output, model_calls=calls).model_dump(mode="json")
