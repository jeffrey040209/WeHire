"""One bounded matching model task, using the shared LangChain provider and recorder."""

import json
import logging
from pydantic import ValidationError
from app.schemas.model_output import list_reply
from app.agents.model_client import AlibabaProvider, retry_once
from app.prompts.matching import SYSTEM_PROMPT, PROMPT, response_template
from app.prompts.rendering import render_prompt
from app.schemas.matching import MatchingOutput, MatchingResult, settle_matching, validate_support
from app.services.experience import range_text

logger = logging.getLogger(__name__)
SAFE_FIELDS = {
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
    "rating_requires_citations",
    "duplicate_criterion_id",
    "criterion_coverage",
    "unauthorised_citation",
    "evidence_source_mismatch",
    "unsupported_quotation",
    "duplicate_citation",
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


def experience_text(snapshot):
    """The backend-counted experience (jobs and internships, never projects) in words: years in the role's
    field, checked against the minimum, and years in its specialisation, which place the level."""
    if snapshot.experience_years is None:
        return "no clearly dated jobs"
    if snapshot.relevant_years is None:
        return f"{snapshot.experience_years} counted years"
    field = snapshot.field_years if snapshot.field_years is not None else snapshot.relevant_years
    return (f"{field} years in the role's field (checked against the minimum experience) and "
        f"{snapshot.relevant_years} years in its specialisation (they place the level); "
        f"{snapshot.experience_years} counted in total")


def level_context(snapshot):
    """One line: the vacancy's levels, the level this candidate is scored at and why, and the backend-counted
    experience, so the model uses those figures instead of recounting dates (and never adds projects)."""
    counted = f"Backend-counted experience (jobs and internships, never projects): {experience_text(snapshot)}."
    if not snapshot.level:
        return f"One level only. {counted}"
    levels = "; ".join(f"{band['level']} ({range_text(band)})" for band in snapshot.levels)
    if snapshot.level_source == "staff":
        why = "chosen by staff"
    elif snapshot.relevant_years is not None:
        why = f"placed by {snapshot.relevant_years} years in the role's specialisation"
    else:
        why = f"placed by {experience_text(snapshot)}"
    return f"{levels}. This candidate is scored as {snapshot.level}, {why}. {counted}"


def rating_list(raw):
    """A reply that is only the list of ratings is the whole answer: read it as {"criteria": [...]}."""
    return list_reply(raw, "criteria", "criterion_id")


def run(context, snapshot, *, provider=None, system_prompt=SYSTEM_PROMPT, agent_name="matching"):
    provider = provider or AlibabaProvider()
    content = render_prompt(
        PROMPT,
        configuration_id=snapshot.configuration_id,
        seniority=snapshot.seniority or "not specified",
        min_experience_years=(
            "not specified"
            if snapshot.min_experience_years is None
            else snapshot.min_experience_years
        ),
        level_context=level_context(snapshot),
        criteria=[c.model_dump(mode="json") for c in snapshot.criteria],
        evidence=[e.model_dump() for e in snapshot.evidence],
        sources=[s.model_dump() for s in snapshot.sources],
        output_schema=MatchingOutput.model_json_schema(),
        quality_feedback=snapshot.quality_feedback or "none",
        response_template=response_template(snapshot.criteria),
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content},
    ]
    def parse(raw):
        output = MatchingOutput.model_validate_json(rating_list(raw))
        changed = settle_matching(output, snapshot)
        if any(changed.values()):
            logger.info("Matching reply repaired: configuration_id=%s %s", snapshot.configuration_id, json.dumps(changed))
        validate_support(output, snapshot)
        return output

    def log(number, issues):
        logger.warning("Matching validation rejected: configuration_id=%s call=%s issues=%s",
            snapshot.configuration_id, number, json.dumps(issues))

    output, calls = retry_once(context, snapshot, messages, parse, provider=provider, agent_name=agent_name,
        purpose="matching", feedback=safe_feedback, log=log)
    return MatchingResult(output=output, model_calls=calls).model_dump(mode="json")
