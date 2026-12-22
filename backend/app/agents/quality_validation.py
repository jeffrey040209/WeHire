"""Quality Validation Agent: one bounded review of a saved screening result.

Deterministic checks (configuration/resume/eligibility drift) run first in the service and are
passed in as `checks`; when any is critical the model is not called at all.
"""

import json
import logging
from pydantic import ValidationError
from app.schemas.model_output import list_reply
from app.agents.model_client import AlibabaProvider, retry_once
from app.prompts.quality_validation import SYSTEM_PROMPT, PROMPT
from app.prompts.rendering import render_prompt
from app.agents.matching import level_context
from app.schemas.quality import QualityOutput, QualityResult, settle_quality, validate_quality

logger = logging.getLogger(__name__)
SAFE_FIELDS = {
    "issues",
    "kind",
    "severity",
    "rule_id",
    "criterion_id",
    "summary",
    "citations",
    "evidence_id",
    "source_id",
    "quote",
}
SAFE_ERRORS = {
    "backend_owned_issue_kind",
    "unknown_rule_id",
    "unknown_criterion_id",
    "contradiction_needs_rule_and_citations",
    "rating_issue_needs_criterion",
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


def eligibility_answers(eligibility):
    """Only the rule, requirement and candidate answers; no internal reasons or IDs beyond rule_id."""
    return [
        {
            "rule_id": r["rule_id"],
            "name": r["name"],
            "requirement": r["requirement"],
            "state": r["state"],
            "answers": [
                {"question": q["question"], "answer": q["answer"]}
                for q in r.get("questions", [])
            ],
        }
        for r in eligibility.get("current", {}).get("rules", [])
    ]


def run(context, snapshot, *, provider=None):
    if any(c.severity == "critical" for c in snapshot.checks):
        return QualityResult(output=QualityOutput(issues=[]), model_calls=0).model_dump(
            mode="json"
        )
    provider = provider or AlibabaProvider()
    content = render_prompt(
        PROMPT,
        today=snapshot.today,
        role_context=snapshot.role_context.model_dump(),
        level_context=level_context(snapshot),
        criteria=[c.model_dump(mode="json") for c in snapshot.criteria],
        evidence=[e.model_dump() for e in snapshot.evidence],
        sources=[s.model_dump() for s in snapshot.sources],
        eligibility=eligibility_answers(snapshot.eligibility),
        calculation=snapshot.calculation,
        recommendation=snapshot.recommendation.model_dump(mode="json"),
        output_schema=QualityOutput.model_json_schema(),
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content},
    ]
    def parse(raw):
        output = QualityOutput.model_validate_json(list_reply(raw, "issues", "kind"))
        if dropped := settle_quality(output, snapshot):
            logger.info("Quality issues dropped as unsupported: configuration_id=%s dropped=%s", snapshot.configuration_id, dropped)
        validate_quality(output, snapshot)
        return output

    def log(number, issues):
        logger.warning("Quality validation rejected: configuration_id=%s call=%s issues=%s",
            snapshot.configuration_id, number, json.dumps(issues))

    output, calls = retry_once(context, snapshot, messages, parse, provider=provider, agent_name="quality_validation",
        purpose="validation", feedback=safe_feedback, log=log)
    return QualityResult(output=output, model_calls=calls).model_dump(mode="json")
