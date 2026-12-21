"""Strict, bounded evidence extraction with per-request accounting; no DB authority."""

import json
import logging
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.evidence_extraction import PROMPT, system_prompt, synthetic_example
from app.prompts.rendering import render_prompt
from app.schemas.evidence import IDENTITY_FIELDS, Evidence, ExtractionOutput, SourceSupportError, drop_unsupported, ground_months, supported_identity, validate_support

logger = logging.getLogger(__name__)

# Never include Pydantic input values or dynamic extra-field names in diagnostics.
_SAFE_FIELDS = frozenset(
    {
        "skills",
        "employment",
        "projects",
        "education",
        "name",
        "citations",
        "segment_key",
        "quote",
        "employer",
        "title",
        "start_date",
        "end_date",
        "description",
        "technologies",
        "institution",
        "qualification",
        "field",
        "grade",
        "employment_type",
        "start_month",
        "end_month",
    }
)
_SUPPORT_ERRORS = frozenset(
    {
        "Duplicate source identifiers",
        "Unsupported source quotation",
        "Empty fact field",
        "Empty fact",
        "Duplicate fact",
    }
)


def validation_feedback(error):
    """Bounded, value-free diagnostics for validation logs."""
    if isinstance(error, ValidationError):
        return [
            {
                "type": item["type"],
                "path": [
                    (
                        part
                        if isinstance(part, int) or part in _SAFE_FIELDS
                        else "unknown_field"
                    )
                    for part in item["loc"]
                ],
            }
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:20]
        ]
    if isinstance(error, SourceSupportError):
        return [
            {
                "type": (
                    str(error)
                    if str(error) in _SUPPORT_ERRORS
                    else "invalid_model_output"
                ),
                "path": [
                    (
                        part
                        if isinstance(part, int) or part in _SAFE_FIELDS
                        else "unknown_field"
                    )
                    for part in error.path
                ],
            }
        ]
    reason = str(error)
    return [{"type": reason if reason in _SUPPORT_ERRORS else "invalid_model_output"}]


def extract(context, snapshot, segments, *, provider=None, first_call=1):
    provider = provider or AlibabaProvider()
    content = render_prompt(
        PROMPT,
        document_id=snapshot.document_id,
        document_version=snapshot.document_version,
        segments=[s.model_dump() for s in segments],
        output_schema=ExtractionOutput.model_json_schema(),
        synthetic_example=synthetic_example(),
    )
    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": content},
    ]
    recorder = getattr(context, "llm_recorder", None)

    context.check()
    number = first_call
    identifier = (
        recorder.start(
            snapshot,
            number,
            None,
            agent_name="evidence_extraction",
            purpose="extraction",
        )
        if recorder
        else None
    )
    observed = CallContext(context, recorder, identifier)

    raw = None
    try:
        raw = provider.generate(snapshot, messages, observed)
        observed.record_response({})
        context.check()
        output = ExtractionOutput.model_validate_json(raw)
        evidence = Evidence.model_validate(output.model_dump(exclude=IDENTITY_FIELDS))
        evidence, removed, total = drop_unsupported(evidence, segments)
        if removed:
            # Values are not logged. Many unsupported facts means the reply is not trustworthy as a whole.
            logger.info("Unsupported facts dropped: document_id=%s removed=%s of %s", snapshot.document_id, removed, total)
            if removed * 4 > total:
                raise SourceSupportError("Unsupported source quotation", ["citations"])
        validate_support(evidence, segments)
        # A month whose date text is not quoted, or that is guessed from a year alone, is dropped, never fails.
        evidence, months_dropped = ground_months(evidence)
        if months_dropped:
            logger.info("Unsupported job months dropped: document_id=%s months=%s", snapshot.document_id, months_dropped)
        identity = supported_identity(output, segments)
        # A wrong or unsupported identity value is dropped, never fails the extraction; values are not logged.
        for field, kept in (("name", identity.name), ("email", identity.email), ("phone", identity.phone)):
            if getattr(output, f"candidate_{field}") is not None and kept is None:
                logger.info("Candidate %s dropped: document_id=%s (not supported by its citation)", field, snapshot.document_id)
        observed.finish("completed", "passed")
        return (evidence, 1, identity)
    except (ValidationError, ValueError, ProviderError) as error:
        invalid = (
            not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        )
        observed.finish(
            "completed" if invalid else "failed",
            "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code,
        )
        if not invalid:
            raise
        feedback = validation_feedback(error)
        logger.warning(
            "Evidence validation rejected: document_id=%s call=%s issues=%s",
            snapshot.document_id,
            number,
            json.dumps(feedback),
        )
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
