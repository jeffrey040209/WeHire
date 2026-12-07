from app.agents.drafting_common import generate
from app.prompts import interview_drafting as prompts


def draft(context, snapshot, *, provider=None):
    return generate(context, snapshot, prompts, provider=provider)
