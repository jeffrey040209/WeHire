"""Strict, bounded evidence extraction with per-request accounting; no DB authority."""
import json
import logging
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.evidence_extraction import system_prompt, repair_prompt, synthetic_example
from app.schemas.evidence import Evidence, SourceSupportError, validate_support, active_snapshot

logger = logging.getLogger(__name__)

# Never include Pydantic input values or dynamic extra-field names in diagnostics.
_SAFE_FIELDS = frozenset({"skills", "employment", "projects", "education", "name", "citations",
    "segment_key", "quote", "employer", "title", "start_date", "end_date", "description",
    "technologies", "institution", "qualification", "field"})
_SUPPORT_ERRORS = frozenset({"Duplicate source identifiers", "Unsupported source quotation",
    "Empty fact field", "Empty fact", "Duplicate fact"})

def validation_feedback(error):
    """Bounded, value-free diagnostics for logs and repair instructions."""
    if isinstance(error, ValidationError):
        return [{"type": item["type"], "path": [part if isinstance(part, int) or part in _SAFE_FIELDS
            else "unknown_field" for part in item["loc"]]}
            for item in error.errors(include_input=False, include_context=False, include_url=False)[:20]]
    if isinstance(error, SourceSupportError):
        return [{"type": str(error) if str(error) in _SUPPORT_ERRORS else "invalid_model_output",
            "path": [part if isinstance(part, int) or part in _SAFE_FIELDS else "unknown_field"
                for part in error.path]}]
    reason = str(error)
    return [{"type": reason if reason in _SUPPORT_ERRORS else "invalid_model_output"}]

def extract(context, snapshot, segments, *, provider=None, first_call=1):
    snapshot = active_snapshot(snapshot)
    provider = provider or AlibabaProvider()
    messages = [{"role":"system", "content":system_prompt()},
        {"role":"user", "content":json.dumps({"document_id":snapshot.document_id,
            "document_version":snapshot.document_version,"segments":[s.model_dump() for s in segments],
            "schema":Evidence.model_json_schema(), "synthetic_example":synthetic_example()})}]
    recorder = getattr(context, "llm_recorder", None)
    parent = None
    for repair in range(snapshot.repair_attempts+1):
        context.check()
        number = first_call + repair
        identifier = recorder.start(snapshot, number, parent, agent_name="evidence_extraction",
            purpose="repair" if repair else "extraction") if recorder else None
        observed = CallContext(context, recorder, identifier)
        parent = identifier
        raw = None
        try:
            raw = provider.generate(snapshot, messages, observed)
            observed.record_response({})
            context.check()
            evidence = Evidence.model_validate_json(raw)
            validate_support(evidence, segments)
            observed.finish("completed", "passed")
            return evidence, repair+1
        except (ValidationError, ValueError, ProviderError) as error:
            invalid = not isinstance(error, ProviderError) or error.code == "invalid_model_output"
            observed.finish("completed" if invalid else "failed", "failed" if invalid else "not_run",
                "invalid_model_output" if invalid else error.code)
            if not invalid:
                raise
            feedback = validation_feedback(error)
            logger.warning("Evidence validation rejected: document_id=%s call=%s issues=%s",
                snapshot.document_id, number, json.dumps(feedback))
            if repair == snapshot.repair_attempts:
                raise ProviderError("invalid_model_output") from None
            repair_data = {"instruction": repair_prompt(), "validation_errors": feedback,
                "previous_output": raw}
            messages = messages[:2] + [{"role":"user", "content":json.dumps(repair_data)}]
        except BaseException:
            observed.finish("interrupted", "not_run", "call_interrupted")
            raise
