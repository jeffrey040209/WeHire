"""One accounted provider call: the candidate's DISC result read against one role, for staff."""
import re
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.schemas.model_output import scrub
from app.prompts.disc_fit import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.disc_fit import DiscFitResult, DiscRoleFit


def validate_fit(fit):
    # Links, HTML and percentages are removed rather than failing the reply; a text left too short still fails.
    return scrub(fit)


def run(context, snapshot, *, provider=None):
    context.check()
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": render_prompt(USER_PROMPT, scores=snapshot.scores,
            role=snapshot.role.model_dump(mode="json"), schema=DiscRoleFit.model_json_schema())}]
    value, calls = request(context, snapshot, provider or AlibabaProvider(), messages, DiscRoleFit, "disc_fit", 1, validate=validate_fit)
    return DiscFitResult(application_id=snapshot.application_id, submission_id=snapshot.submission_id,
        fit=value, model_calls=calls).model_dump(mode="json")
