"""One accounted provider request per candidate attempt; matching support rules are shared."""
from app.agents import matching
from app.prompts.candidate_discovery import SYSTEM_PROMPT


def evaluate(context, snapshot, *, provider=None):
    return matching.run(context, snapshot, provider=provider,
        system_prompt=matching.SYSTEM_PROMPT + "\n" + SYSTEM_PROMPT, agent_name="candidate_discovery")
