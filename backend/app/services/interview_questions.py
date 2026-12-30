"""Technical interview question bank: one set of questions per level, the same for every candidate at that level.

Approving the role writes the questions of every level that has none yet (when recruitment automation is on);
staff can also press Write questions for a level once the role is approved. One AI call reads the role and the criteria of
its approved scorecard at that level and writes the number of questions asked for (3 by default), one of them a
coding question when the role writes code, in the level's coding language when staff set one. Each question is
labelled with the skill it tests. Staff then edit,
delete or add questions. Writing again replaces the AI's questions and keeps the ones staff added. The prep sheet
shows the questions of the candidate's level.
"""
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select

from app.services import ai_models
from app.agents import interview_questions as agent
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.security import role_names
from app.crud import jobs as job_store, vacancies as vacancy_store
from app.models import InterviewQuestionBank, Vacancy, VacancyAssignment, VacancyLifecycle
from app.schemas.interview_questions import DEFAULT_WRITE, default_difficulty, MAX_LANGUAGE, MAX_QUESTIONS, Question, QuestionsResult, QuestionsSnapshot, SnapshotCriterion
from app.services import audit, interview_competencies as setup, jobs

TASK = "interview.questions"
RUNNING = {"queued", "running"}


def _bank(db, vacancy_id, level, *, lock=False):
    query = select(InterviewQuestionBank).where(InterviewQuestionBank.vacancy_id == vacancy_id, InterviewQuestionBank.level == level)
    return db.scalar(query.with_for_update() if lock else query)


def _levels(db, vacancy_id):
    """The role's levels ([""] for one level) and its interview_competencies row (old technical criteria names)."""
    return setup._levels(setup._role(db, vacancy_id)), setup._row(db, vacancy_id)


QUESTION_FIELDS = set(Question.model_fields) - {"skill"}


def _question(item, legacy):
    """A stored question in today's shape: questions written before skill labels take the name of the technical
    criterion they were written for."""
    out = {k: v for k, v in item.items() if k in QUESTION_FIELDS}
    out["skill"] = item.get("skill") or legacy.get(item.get("criterion_key") or "", "")
    return out


def _role_criteria(db, config, level):
    """The approved scorecard's criteria at this level (all of them on a one-level role), heaviest first."""
    rows = [c for c in vacancy_store.criteria(db, config.id) if (c.level or "") == level or not level]
    rows.sort(key=lambda c: -(float(c.weight) if c.weight is not None else 0))
    return [SnapshotCriterion(name=c.name[:200], description=(c.description or "")[:1000],
        weight=float(c.weight) if c.weight is not None else None) for c in rows[:20]]


def _running(db, bank):
    job = job_store.get(db, bank.job_id) if bank and bank.job_id else None
    return job if job and job.status in RUNNING else None


def _years(config, level):
    """The years of experience a level covers, as words for the model, e.g. "2 to 5 years"."""
    band = next((b for b in (config.levels or []) if b.get("level") == level), None) if level else None
    low, high = (band.get("min_years"), band.get("max_years")) if band else (config.min_experience_years, None)
    if low is None:
        return ""
    return f"{low} to {high} years" if high is not None else f"{low}+ years"


# ---------- reading ----------

def view(db, auth, vacancy_id):
    return _view(db, setup._vacancy(db, auth, vacancy_id))


def _difficulty(bank, config, level):
    """The level's coding difficulty: what staff chose, else the level's default (the role's seniority on a
    one-level role)."""
    return (bank.coding_difficulty if bank else "") or default_difficulty(level or (config.seniority if config else ""))


def _view(db, vacancy):
    levels, card = _levels(db, vacancy.id)
    role = setup._role(db, vacancy.id)
    legacy = setup.legacy_names(card)
    banks = {b.level: b for b in db.scalars(select(InterviewQuestionBank)
        .where(InterviewQuestionBank.vacancy_id == vacancy.id, InterviewQuestionBank.deleted_at.is_(None)))}
    items = []
    for level in levels:
        bank = banks.get(level)
        job = job_store.get(db, bank.job_id) if bank and bank.job_id else None
        items.append({"level": level, "questions": [_question(q, legacy) for q in bank.questions or []] if bank else [],
            "revision": bank.revision if bank else 0, "coding_language": (bank.coding_language or "")[:MAX_LANGUAGE] if bank else "",
            "coding_difficulty": _difficulty(bank, role, level), "job": setup._job_view(job)})
    return {"levels": [level for level in levels if level], "banks": items,
        "can_write": setup._approved_configuration(db, vacancy.id) is not None and configured(get_settings()) and vacancy.status != "archived",
        "role_approved": setup._approved_configuration(db, vacancy.id) is not None,
        "can_edit": vacancy.status != "archived"}


def overview(db, auth):
    """The Question Bank page's vacancy list: the open vacancies the user is on, with how many technical questions
    (every level of the role) and behavioural competencies each has. Archived vacancies are left out."""
    vacancies = list(db.scalars(select(Vacancy).where(
        Vacancy.id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == auth.user.id)),
        Vacancy.id.not_in(select(VacancyLifecycle.vacancy_id).where(VacancyLifecycle.status == "archived")))))
    ids = [v.id for v in vacancies]
    banks = {}
    for bank in db.scalars(select(InterviewQuestionBank).where(InterviewQuestionBank.vacancy_id.in_(ids),
            InterviewQuestionBank.deleted_at.is_(None))) if ids else []:
        banks.setdefault(bank.vacancy_id, []).append(bank)
    defaults = len(setup.company_defaults(db))
    items = []
    for vacancy in vacancies:
        levels, row = _levels(db, vacancy.id)
        technical = sum(len([q for q in b.questions or [] if q.get("question")]) for b in banks.get(vacancy.id, []) if b.level in levels)
        items.append({"id": vacancy.id, "title": vacancy.title, "status": vacancy.status, "technical": technical,
            "behavioural": len(row.competencies or []) if row else defaults})
    order = {"approved": 0, "draft": 1}
    items.sort(key=lambda v: (order.get(v["status"], 1), v["title"].casefold(), v["id"]))
    return {"vacancies": items}


def for_prep(db, vacancy_id, state=None):
    """Every level's questions in the prep sheet's question shape, each with the skill it tests as its topic; from
    state (setup.state_for) when given, else the vacancy's questions as they are now."""
    state = state or setup.question_state(db, vacancy_id)
    out = []
    for level, questions in state["banks"].items():
        if level not in state["levels"]:
            continue
        out.extend({"question": q.get("question") or "", "topic": _question(q, state["names"])["skill"],
            "level": level, "purpose": "", "look_for": list(q.get("key_points") or [])[:6], "answer": q.get("answer") or "", "solution": q.get("solution") or "",
            "type": q.get("type") or "", "answer_levels": list(q.get("answer_levels") or []), "red_flags": list(q.get("red_flags") or []),
            "follow_ups": list(q.get("follow_ups") or [])} for q in questions if q.get("question"))
    return out


def for_feedback(db, vacancy_id, level, state=None):
    """(level, questions) for an interview feedback form: the questions of the candidate's level, or of the only
    level when the role has one; (None, []) when the level is unknown on a role with several. From state when given."""
    state = state or setup.question_state(db, vacancy_id)
    levels = state["levels"]
    chosen = level if level in levels else levels[0] if len(levels) == 1 else None
    if chosen is None:
        return None, []
    return chosen, [_question(q, state["names"]) for q in state["banks"].get(chosen) or [] if q.get("question") and q.get("key")]


# ---------- staff edits ----------

def save(db, auth, vacancy_id, payload):
    vacancy = setup._vacancy(db, auth, vacancy_id, lock=True)
    setup._writable(vacancy)
    levels, _ = _levels(db, vacancy.id)
    if payload.level not in levels:
        raise setup.InterviewSetupError(422, "This role does not have that level. Reload the page.")
    bank = _bank(db, vacancy.id, payload.level, lock=True)
    if (bank.revision if bank else 0) != payload.revision:
        raise setup.InterviewSetupError(409, "Someone changed these questions since you opened them. Reload the page and try again.")
    if _running(db, bank):
        raise setup.InterviewSetupError(409, "Wait for the AI questions to finish, then edit them.")
    questions = setup._keyed([q.model_dump(mode="json") for q in payload.questions])
    texts = [" ".join(q["question"].casefold().split()) for q in questions]
    if len(texts) != len(set(texts)):
        raise setup.InterviewSetupError(422, "The same question is in the list twice. Remove one of them.")
    setup.freeze_started(db, vacancy.id)
    if bank is None:
        bank = InterviewQuestionBank(vacancy_id=vacancy.id, level=payload.level, revision=0)
        db.add(bank)
    if payload.coding_language is not None:
        bank.coding_language = payload.coding_language
    bank.questions, bank.revision, bank.updated_by_id = questions, (bank.revision or 0) + 1, auth.user.id
    audit.record(db, "interview.questions_saved", actor_id=auth.user.id, vacancy_id=vacancy.id)
    db.commit()
    return _view(db, vacancy)


# ---------- AI questions ----------

def enqueue(db, auth, vacancy_id, payload, key=None):
    """Queue one AI call that writes a level's questions; pressing again while it runs returns it."""
    vacancy = setup._vacancy(db, auth, vacancy_id, lock=True)
    setup._writable(vacancy)
    levels, _ = _levels(db, vacancy.id)
    config = setup._approved_configuration(db, vacancy.id)
    if config is None:
        raise setup.InterviewSetupError(409, "Approve the role configuration before writing questions.")
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        raise setup.InterviewSetupError(503, "AI is unavailable until the model is configured.")
    if payload.level not in levels:
        raise setup.InterviewSetupError(422, "This role does not have that level. Reload the page.")
    _queue(db, vacancy, config, payload.level, auth.user.id, settings, count=payload.count, coding=payload.coding,
           coding_language=payload.coding_language, coding_difficulty=payload.coding_difficulty, key=key)
    db.commit()
    return _view(db, vacancy)


def _queue(db, vacancy, config, level, user_id, settings, *, count, coding, coding_language=None, coding_difficulty=None, key=None):
    """Queue the AI call for one level's questions without committing; a call already running is left alone."""
    bank = _bank(db, vacancy.id, level, lock=True)
    if _running(db, bank):
        return None
    if bank is None:
        bank = InterviewQuestionBank(vacancy_id=vacancy.id, level=level, questions=[], revision=0, updated_by_id=user_id)
        db.add(bank)
        db.flush()
    if coding_language is not None:
        bank.coding_language = coding_language
    if coding_difficulty is not None:
        bank.coding_difficulty = coding_difficulty
    snapshot = QuestionsSnapshot(vacancy_id=vacancy.id, bank_id=bank.id, configuration_id=config.id, source_revision=config.revision,
        role_title=(config.title or vacancy.title)[:200], level=level or (config.seniority or "")[:16],
        years=_years(config, level), jd=(config.jd or "")[:20000], responsibilities=(config.responsibilities or "")[:20000],
        coding_language=(bank.coding_language or "")[:MAX_LANGUAGE], coding_difficulty=_difficulty(bank, config, level),
        criteria=_role_criteria(db, config, level),
        count=count, coding=coding, model=settings.llm_model, base_url=settings.llm_base_url,
        temperature=settings.llm_temperature, max_tokens=min(settings.llm_max_tokens, 8000),
        timeout_seconds=min(max(settings.scorecard_timeout_seconds, 120), 300))
    body = snapshot.model_dump(mode="json")
    job, created = job_store.insert_once(db, dict(requested_by_id=user_id, vacancy_id=vacancy.id, application_id=None,
        task_type=TASK, payload=body, payload_hash=jobs.digest(snapshot.model_dump_json()),
        idempotency_hash=jobs.digest(f"interview-questions:{vacancy.id}:{level}:{key or uuid4().hex}"),
        status="queued", attempts=0, max_attempts=min(settings.job_max_attempts, 2), available_at=job_store.clock(db)))
    if job.deleted_at is not None or job.task_type != TASK or job.payload != body:
        raise setup.InterviewSetupError(409, "That request key belongs to different work.")
    bank.job_id = job.id
    if created:
        audit.job_event(db, job, "job.enqueued")
    return job


def on_approval(db, vacancy, config, actor_id):
    """Write the Technical questions of every level that has none yet, as if staff pressed Write with AI with the
    tab's defaults (3 questions, coding allowed, the level's coding language or any, and its coding difficulty). Levels that already have
    questions, or whose questions are being written, are left alone: the bank is shared by every version, so a
    later approval never replaces what staff kept. Runs inside the approval transaction, each level in a
    savepoint, and never blocks approval: a level that can't be queued is skipped and staff can press Write."""
    settings = ai_models.applied(db, get_settings())
    if not configured(settings) or vacancy.status == "archived":
        return []
    queued = []
    for level in setup._levels(config):
        bank = _bank(db, vacancy.id, level)
        if bank is not None and (bank.questions or _running(db, bank)):
            continue
        try:
            with db.begin_nested():
                job = _queue(db, vacancy, config, level, actor_id, settings, count=DEFAULT_WRITE, coding=True,
                             key=f"approval:{config.id}")
        except (setup.InterviewSetupError, ValidationError):
            continue
        if job is not None:
            queued.append(job.id)
    return queued


def scope_valid(db, job):
    """Requested by HR or a hiring manager still assigned to the live vacancy; the job is its bank's current one."""
    user = job_store.user(db, job.requested_by_id)
    if user is None or job.application_id is not None or not role_names(db, user.id).intersection({"hr", "hiring_manager"}):
        return False
    vacancy = job_store.scoped_vacancy(db, user.id, job.vacancy_id)
    bank = db.get(InterviewQuestionBank, (job.payload or {}).get("bank_id") or 0)
    return (vacancy is not None and vacancy.status != "archived" and bank is not None and bank.deleted_at is None
        and bank.vacancy_id == job.vacancy_id and bank.job_id == job.id)


def process(context, snapshot):
    context.check()
    return agent.run(context, snapshot)


def finish(db, job, raw):
    """Replace the level's AI questions; questions staff added themselves are kept after them."""
    snapshot = QuestionsSnapshot.model_validate(job.payload)
    result = QuestionsResult.model_validate(raw)
    bank = db.get(InterviewQuestionBank, snapshot.bank_id, with_for_update=True)
    if (bank is None or bank.job_id != job.id or job.vacancy_id != snapshot.vacancy_id or bank.vacancy_id != snapshot.vacancy_id
            or result.vacancy_id != snapshot.vacancy_id or result.bank_id != snapshot.bank_id):
        raise ValueError("Interview questions scope mismatch")
    output = agent.distinct(result.output, snapshot.count, snapshot.coding)
    written = [{"key": setup._key(), **item.model_dump(mode="json"), "source": "ai"} for item in output.questions]
    own = [q for q in bank.questions or [] if q.get("source") == "staff"]
    setup.freeze_started(db, bank.vacancy_id)
    bank.questions = (written + own)[:MAX_QUESTIONS]
    bank.revision = (bank.revision or 0) + 1
    return result.model_dump(mode="json")
