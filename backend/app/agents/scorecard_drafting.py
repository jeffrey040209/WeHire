"""Alibaba adapter and bounded, schema-validated scorecard drafting.

No database transactions, tools, candidate data or approval authority here.
JSON Object mode is deliberately portable; Pydantic performs strict domain checks.
"""
import json
from pydantic import ValidationError
from app.core.config import get_settings
from app.schemas.scorecard import GenerationResult, Proposal, active_snapshot
from app.prompts.scorecard_drafting import system_prompt, repair_prompt, synthetic_example


from app.agents.model_client import (AlibabaProvider as SharedAlibabaProvider, ProviderError, CallContext, configured, valid_endpoint)


class AlibabaProvider(SharedAlibabaProvider):
    """Compatibility adapter preserves scorecard-local settings injection."""
    def __init__(self, settings=None, *, transport=None):
        super().__init__(settings or get_settings(), transport=transport)


def draft(context, snapshot, *, provider=None):
    snapshot = active_snapshot(snapshot)
    provider = provider or AlibabaProvider()
    data = {"brief": snapshot.brief.model_dump(), "revision_request": snapshot.instruction,
            "previous_proposal": snapshot.previous_proposal.model_dump(mode="json") if snapshot.previous_proposal else None,
            "schema": Proposal.model_json_schema(), "synthetic_example": synthetic_example()}
    messages = [{"role": "system", "content": system_prompt()}, {"role": "user", "content": json.dumps(data)}]
    recorder=getattr(context,"llm_recorder",None)
    previous_call_id=None
    for call in range(snapshot.repair_attempts + 1):
        context.check()
        identifier=recorder.start(snapshot,call+1,previous_call_id) if recorder else None
        observed=CallContext(context,recorder,identifier)
        previous_call_id=identifier
        try:
            raw = provider.generate(snapshot, messages, observed)
            # Custom/mock adapters without metadata still produce an explicit unknown-usage row.
            observed.record_response({})
            context.check()
            proposal = Proposal.model_validate_json(raw)
            observed.finish("completed","passed")
            return GenerationResult(proposal=proposal, provider=snapshot.provider, model=snapshot.model,
                prompt_version=snapshot.prompt_version, schema_version=snapshot.schema_version,
                source_revision=snapshot.source_revision, configuration_id=snapshot.configuration_id,
                model_calls=call + 1).model_dump(mode="json")
        except (ValidationError, ProviderError) as error:
            invalid=isinstance(error,ValidationError) or error.code=="invalid_model_output"
            observed.finish("completed" if invalid else "failed","failed" if invalid else "not_run",
                "invalid_model_output" if invalid else error.code)
            if isinstance(error, ProviderError) and error.code != "invalid_model_output":
                raise
            if call == snapshot.repair_attempts:
                raise ProviderError("invalid_model_output") from None
            # Fresh bounded repair request, not an unbounded conversation. No raw model text is logged/stored.
            messages = messages[:2] + [{"role": "user", "content":
                repair_prompt()}]
        except BaseException:
            observed.finish("interrupted","not_run","call_interrupted")
            raise
