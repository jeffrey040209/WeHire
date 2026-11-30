"""Strict, bounded evidence extraction with per-request accounting; no DB authority."""
import json
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.evidence_extraction import system_prompt, REPAIR_PROMPT
from app.schemas.evidence import Evidence, validate_support

def extract(context, snapshot, segments, *, provider=None, first_call=1):
    provider = provider or AlibabaProvider()
    messages = [{"role":"system", "content":system_prompt(snapshot.schema_version)},
        {"role":"user", "content":json.dumps({"document_id":snapshot.document_id,
            "document_version":snapshot.document_version,"segments":[s.model_dump() for s in segments],
            "schema":Evidence.model_json_schema()})}]
    recorder = getattr(context, "llm_recorder", None)
    parent = None
    for repair in range(snapshot.repair_attempts+1):
        context.check()
        number = first_call + repair
        identifier = recorder.start(snapshot, number, parent, agent_name="evidence_extraction",
            purpose="repair" if repair else "extraction") if recorder else None
        observed = CallContext(context, recorder, identifier)
        parent = identifier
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
            if repair == snapshot.repair_attempts:
                raise ProviderError("invalid_model_output") from None
            messages = messages[:2] + [{"role":"user", "content":REPAIR_PROMPT}]
        except BaseException:
            observed.finish("interrupted", "not_run", "call_interrupted")
            raise
