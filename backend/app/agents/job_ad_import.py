"""One accounted provider call: a pasted job ad read into role form fields. No database access."""
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.prompts.job_ad_import import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.job_ad_import import ImportedAd, ImportResult


def run(context, snapshot, *, provider=None):
    context.check()
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": render_prompt(USER_PROMPT, text=snapshot.text, schema=ImportedAd.model_json_schema())}]
    value, calls = request(context, snapshot, provider or AlibabaProvider(), messages, ImportedAd, "job_ad_import", 1)
    return ImportResult(configuration_id=snapshot.configuration_id, ad=value, model_calls=calls).model_dump(mode="json")
