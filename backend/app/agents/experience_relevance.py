"""One bounded call judging which extracted jobs relate to the vacancy; counting stays in code."""
import json
import logging

from pydantic import ValidationError

from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.experience_relevance import PROMPT, SYSTEM_PROMPT, synthetic_example
from app.prompts.rendering import render_prompt
from app.schemas.evidence import RelevanceOutput, check_relevance

logger = logging.getLogger(__name__)


def judge(context, snapshot, employment, *, provider=None, call_number=1):
    """Relevance for each employment fact, in order (job 1 is employment[0]). Raises ProviderError when the
    call fails or its reply is not a complete, valid judgment; values are never logged."""
    provider = provider or AlibabaProvider()
    role = snapshot.relevance_role.model_dump()
    jobs = [{"job": number, "title": job.title, "employer": job.employer, "type": job.employment_type,
        "description": job.description} for number, job in enumerate(employment, 1)]
    content = render_prompt(PROMPT, role=role, jobs=jobs, output_schema=RelevanceOutput.model_json_schema(),
        synthetic_example=synthetic_example())
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]
    recorder = getattr(context, "llm_recorder", None)
    context.check()
    identifier = recorder.start(snapshot, call_number, None, agent_name="experience_relevance", purpose="relevance") if recorder else None
    observed = CallContext(context, recorder, identifier)
    try:
        raw = provider.generate(snapshot, messages, observed)
        observed.record_response({})
        context.check()
        output = RelevanceOutput.model_validate_json(raw)
        check_relevance(output.jobs, len(employment))
        observed.finish("completed", "passed")
        return sorted(output.jobs, key=lambda item: item.job)
    except (ValidationError, ValueError, ProviderError) as error:
        invalid = not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        observed.finish("completed" if invalid else "failed", "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code)
        if not invalid:
            raise
        logger.warning("Experience relevance rejected: document_id=%s jobs=%s issue=%s", snapshot.document_id, len(employment),
            json.dumps(type(error).__name__))
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
