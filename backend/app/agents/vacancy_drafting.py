from app.agents.drafting_common import generate
from app.prompts import vacancy_drafting as prompts


def draft(context, snapshot, *, passages=(), provider=None):
    return generate(context, snapshot, prompts, passages=passages, provider=provider)
