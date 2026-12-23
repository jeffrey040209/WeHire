"""One accounted provider call: follow-up interview questions for the candidate's weakest criteria."""
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.prompts.interview_prep import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.interview_prep import PrepOutput, PrepResult


def keep_known(output, snapshot):
    """Questions for criteria the snapshot did not ask about, and repeats, are dropped; nothing left fails the reply."""
    wanted, seen, kept = {gap.criterion_id for gap in snapshot.gaps}, set(), []
    for gap in output.gaps:
        if gap.criterion_id in wanted and gap.criterion_id not in seen:
            seen.add(gap.criterion_id)
            kept.append(gap)
    if not kept:
        raise ValueError("no_known_criteria")
    order = [gap.criterion_id for gap in snapshot.gaps]
    return output.model_copy(update={"gaps": sorted(kept, key=lambda gap: order.index(gap.criterion_id))})


def run(context, snapshot, *, provider=None):
    context.check()
    gaps = [gap.model_dump(mode="json") for gap in snapshot.gaps]
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": render_prompt(USER_PROMPT, role={"title": snapshot.role_title,
            "level": snapshot.level or None, "round": snapshot.round_name or "Interview"}, gaps=gaps, schema=PrepOutput.model_json_schema())}]
    output, calls = request(context, snapshot, provider or AlibabaProvider(), messages, PrepOutput, "interview_prep", 1,
        validate=lambda value: keep_known(value, snapshot))
    return PrepResult(application_id=snapshot.application_id, screening_result_id=snapshot.screening_result_id,
        output=output, model_calls=calls).model_dump(mode="json")
