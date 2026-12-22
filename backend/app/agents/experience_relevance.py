"""One bounded call judging which extracted jobs relate to the vacancy; counting stays in code."""
import json
import logging

from app.schemas.model_output import list_reply
from app.agents.model_client import AlibabaProvider, retry_once
from app.prompts.experience_relevance import PROMPT, SYSTEM_PROMPT, synthetic_example
from app.prompts.rendering import render_prompt
from app.schemas.evidence import RelevanceOutput, check_relevance

logger = logging.getLogger(__name__)

def judge(context, snapshot, employment, *, provider=None, call_number=1):
    """Relevance for each employment fact, in order (job 1 is employment[0]), and the calls used. Raises
    ProviderError when the call fails or its reply is still not a complete, valid judgment after one retry; values
    are never logged."""
    provider = provider or AlibabaProvider()
    role = snapshot.relevance_role.model_dump()
    jobs = [{"job": number, "title": job.title, "employer": job.employer, "type": job.employment_type,
        "description": job.description} for number, job in enumerate(employment, 1)]
    content = render_prompt(PROMPT, role=role, jobs=jobs, output_schema=RelevanceOutput.model_json_schema(),
        synthetic_example=synthetic_example())
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]
    def parse(raw):
        output = RelevanceOutput.model_validate_json(list_reply(raw, "jobs", "job"))
        check_relevance(output.jobs, len(employment))
        return sorted(output.jobs, key=lambda item: item.job)

    def feedback(error):
        return [{"type": type(error).__name__}]

    def log(number, issues):
        logger.warning("Experience relevance rejected: document_id=%s jobs=%s call=%s issue=%s", snapshot.document_id,
            len(employment), number, json.dumps(issues))

    return retry_once(context, snapshot, messages, parse, provider=provider, agent_name="experience_relevance",
        purpose="relevance", feedback=feedback, log=log, first_call=call_number)
