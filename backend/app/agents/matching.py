"""One bounded matching model task, using the shared LangChain provider and recorder."""

import json
import logging
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.matching import SYSTEM_PROMPT, PROMPT, response_template
from app.prompts.rendering import render_prompt
from app.schemas.matching import MatchingOutput, MatchingResult, validate_support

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
    recorder = getattr(context, "llm_recorder", None)
    context.check()
    identifier = (
        recorder.start(snapshot, 1, None, agent_name=agent_name, purpose="matching")
        if recorder
        else None
    )

    observed = CallContext(context, recorder, identifier)
    raw = None
    try:
        raw = provider.generate(snapshot, messages, observed)
        observed.record_response({})
        context.check()
        output = MatchingOutput.model_validate_json(raw)
        validate_support(output, snapshot)
        observed.finish("completed", "passed")
        return MatchingResult(output=output, model_calls=1).model_dump(mode="json")
    except (ValueError, ProviderError) as error:
        invalid = (
            not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        )
        feedback = safe_feedback(error) if invalid else None
        observed.finish(
            "completed" if invalid else "failed",
            "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code,
            validation_errors=feedback,
        )
        if not invalid:
            raise
        logger.warning(
            "Matching validation rejected: configuration_id=%s issues=%s",
            snapshot.configuration_id,
            json.dumps(feedback),
        )
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
