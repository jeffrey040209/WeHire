"""One level's technical interview questions, written from the role and its approved scorecard criteria: one accounted
provider call per batch of up to BATCH questions. Later batches see the questions already written so they do not repeat
them; only the first batch may hold the coding question."""
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.prompts.interview_questions import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.interview_questions import BATCH, QuestionsOutput, QuestionsResult, QuestionsWritten


def fold(text):
    return " ".join(text.casefold().split())


def distinct(output, count, coding=True, written=()):
    """Repeated questions (case-insensitive, also against the earlier batches' written ones) are dropped, at most one
    coding question is kept (none when coding is off), and the first count are kept; fewer than count fails the reply."""
    seen, kept, coded = {fold(text) for text in written}, [], False
    for item in output.questions:
        folded = fold(item.question)
        if folded in seen or (item.type == "coding" and (coded or not coding)):
            continue
        seen.add(folded)
        coded = coded or item.type == "coding"
        kept.append(item)
    if len(kept) < count:
        raise ValueError("too_few_distinct_questions")
    return output.model_copy(update={"questions": kept[:count]})


def run(context, snapshot, *, provider=None):
    provider = provider or AlibabaProvider()
    role = {"title": snapshot.role_title, "level": snapshot.level or None, "years": snapshot.years or None,
        "description": snapshot.jd or None, "responsibilities": snapshot.responsibilities or None}
    criteria = [{"name": c.name, "description": c.description or None, "weight": c.weight} for c in snapshot.criteria] or None
    kept, calls = [], 0
    while len(kept) < snapshot.count:
        context.check()
        size, first = min(BATCH, snapshot.count - len(kept)), not kept
        coding = snapshot.coding and first
        written = [item.question for item in kept]
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": render_prompt(USER_PROMPT, role=role, criteria=criteria,
                request={"count": size, "coding": coding,
                    "coding_language": (snapshot.coding_language or None) if coding else None,
                    "coding_difficulty": (snapshot.coding_difficulty or None) if coding else None,
                    "written": written or None}, schema=QuestionsOutput.model_json_schema())}]
        output, used = request(context, snapshot, provider, messages, QuestionsOutput, "interview_questions", calls + 1,
            validate=lambda value, size=size, coding=coding, written=written: distinct(value, size, coding, written))
        kept.extend(output.questions)
        calls += used
    return QuestionsResult(vacancy_id=snapshot.vacancy_id, bank_id=snapshot.bank_id, output=QuestionsWritten(questions=kept),
        model_calls=calls).model_dump(mode="json")
