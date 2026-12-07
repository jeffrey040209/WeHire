"""Alibaba adapter and bounded, schema-validated scorecard drafting.

No database transactions, tools, candidate data or approval authority here.
JSON Object mode is deliberately portable; Pydantic performs strict domain checks.
"""
from pydantic import ValidationError
from app.core.config import get_settings
from app.schemas.scorecard import GenerationResult, Proposal
from app.prompts.scorecard_drafting import PROMPT, system_prompt, repair_prompt, synthetic_example
from app.prompts.rendering import render_prompt


from app.agents.model_client import (AlibabaProvider as SharedAlibabaProvider, ProviderError, CallContext, configured, valid_endpoint)


class AlibabaProvider(SharedAlibabaProvider):
    """Compatibility adapter preserves scorecard-local settings injection."""
    def __init__(self, settings=None, *, transport=None):
        super().__init__(settings or get_settings(), transport=transport)


def draft(context, snapshot, *, provider=None):
    provider = provider or AlibabaProvider()
    # Salary is advertised pay, not scorecard evidence; keep it out of the scorecard prompt.
    content = render_prompt(PROMPT, brief=snapshot.brief.model_dump(exclude={"salary_min", "salary_max", "salary_currency", "salary_period"}),
        revision_request=snapshot.instruction,
        previous_proposal=snapshot.previous_proposal.model_dump(mode="json") if snapshot.previous_proposal else None,
        output_schema=Proposal.model_json_schema(), synthetic_example=synthetic_example())
    messages = [{"role": "system", "content": system_prompt()}, {"role": "user", "content": content}]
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
                render_prompt(repair_prompt(),seniority=snapshot.brief.seniority,output_schema=Proposal.model_json_schema())}]
        except BaseException:
            observed.finish("interrupted","not_run","call_interrupted")
            raise
