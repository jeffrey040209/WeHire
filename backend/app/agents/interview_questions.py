"""One accounted provider call: one level's technical interview questions, written from the role and its approved scorecard criteria."""
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.prompts.interview_questions import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.interview_questions import QuestionsOutput, QuestionsResult


def distinct(output, count, coding=True):
    """Repeated questions (case-insensitive) are dropped, at most one coding question is kept (none when coding is
    off), and the first count are kept; fewer than count fails the reply."""
    seen, kept, coded = set(), [], False
    for item in output.questions:
        folded = " ".join(item.question.casefold().split())
        if folded in seen or (item.type == "coding" and (coded or not coding)):
            continue
        seen.add(folded)
        coded = coded or item.type == "coding"
        kept.append(item)
    if len(kept) < count:
        raise ValueError("too_few_distinct_questions")
    return output.model_copy(update={"questions": kept[:count]})


def run(context, snapshot, *, provider=None):
    context.check()
    role = {"title": snapshot.role_title, "level": snapshot.level or None, "years": snapshot.years or None,
        "description": snapshot.jd or None, "responsibilities": snapshot.responsibilities or None}
    criteria = [{"name": c.name, "description": c.description or None, "weight": c.weight} for c in snapshot.criteria] or None
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": render_prompt(USER_PROMPT, role=role, criteria=criteria,
            request={"count": snapshot.count, "coding": snapshot.coding,
                "coding_language": (snapshot.coding_language or None) if snapshot.coding else None}, schema=QuestionsOutput.model_json_schema())}]
    output, calls = request(context, snapshot, provider or AlibabaProvider(), messages, QuestionsOutput, "interview_questions", 1,
        validate=lambda value: distinct(value, snapshot.count, snapshot.coding))
    return QuestionsResult(vacancy_id=snapshot.vacancy_id, bank_id=snapshot.bank_id, output=output, model_calls=calls).model_dump(mode="json")
