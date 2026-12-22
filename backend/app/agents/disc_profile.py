"""One accounted provider call for commentary; no score calculation or repair call."""
import re
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.schemas.model_output import scrub
from app.prompts.disc_profile import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.disc_report import DiscCommentary, DiscReportResult


def commentary_schema():
    """Ask only for the personality overview; legacy prose fields stay readable for older reports."""
    schema = DiscCommentary.model_json_schema()
    for name in ("work_preferences", "reflection_questions"):
        schema["properties"].pop(name, None)
    return schema


def validate_commentary(commentary):
    # Links, HTML and percentages are removed rather than failing the reply; a text left too short still fails.
    return scrub(commentary)


def run(context, snapshot, *, provider=None):
    context.check()
    messages = [{"role":"system","content":SYSTEM_PROMPT},
        {"role":"user","content":render_prompt(USER_PROMPT, scores=snapshot.scores, schema=commentary_schema())}]
    value, calls = request(context, snapshot, provider or AlibabaProvider(), messages,
        DiscCommentary, "disc_profile", 1, validate=validate_commentary)
    return DiscReportResult(submission_id=snapshot.submission_id, method_id=snapshot.method_id,
        commentary=value, model_calls=calls).model_dump(mode="json")
