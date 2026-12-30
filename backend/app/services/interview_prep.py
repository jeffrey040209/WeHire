"""Interview prep sheet: everything an interviewer should know before an interview, on one page.

Almost all of it is read from what screening already produced: the score, the weakest and strongest
criteria with their reasons and resume quotes, the minimum-years / CGPA checks and eligibility answers
still to confirm, the role's saved interview questions and the DISC role fit. The only new work is the
follow-up questions under each weak criterion, written by one AI call when staff press Generate, then
saved (and editable) so opening or printing the sheet never costs anything.
"""
from datetime import UTC, datetime
from uuid import uuid4

from app.services import ai_models
from app.agents import interview_prep as agent
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.core.security import role_names
from app.crud import documents as document_store, drafting as drafting_store, interviews as store, jobs as job_store
from app.crud import review as review_store, vacancies as vacancy_store
from app.schemas.interview_prep import MAX_GAPS, PrepGap, PrepResult, PrepSnapshot
from app.services import application_policy, audit, disc_fit, documents, interview_competencies as competencies, interview_questions, interviews, jobs, review

TASK = "interview.prep"
WEAK_RATING = 2


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _quotes(criterion, limit=3):
    return [str(c.get("quote") or "")[:400] for c in criterion.get("citations") or [] if c.get("quote")][:limit]


def _unmentioned(criterion):
    """Rated 0 with nothing quoted: the resume says nothing about it, so it is a question to confirm, not a gap."""
    return _number(criterion.get("rating")) == 0 and not criterion.get("citations")


def _assessed(calculation):
    return [c for c in (calculation or {}).get("criteria") or [] if c.get("state", "assessed") == "assessed" and c.get("rating") is not None]


def gaps_from(calculation, recommendation=None):
    """The weakest criteria (rated 0-2 of 4, with something on the resume), lowest rating then highest weight first."""
    reasons = {g.get("criterion_id"): g for g in (recommendation or {}).get("gaps") or []}
    weak = [c for c in _assessed(calculation) if _number(c["rating"]) <= WEAK_RATING and not _unmentioned(c)]
    weak.sort(key=lambda c: (_number(c["rating"]), -_number(c.get("weight"))))
    out = []
    for c in weak[:MAX_GAPS]:
        reason = reasons.get(c["criterion_id"]) or {}
        out.append({"criterion_id": c["criterion_id"], "name": c.get("name") or "Criterion", "description": c.get("description") or "",
            "rating": c["rating"], "significance": reason.get("significance"),
            "why": (reason.get("explanation") or c.get("explanation") or "").strip(), "quotes": _quotes(c)})
    return out


def strengths_from(calculation, limit=4):
    strong = [c for c in _assessed(calculation) if _number(c["rating"]) >= 3]
    strong.sort(key=lambda c: (-_number(c["rating"]), -_number(c.get("weight"))))
    return [{"criterion_id": c["criterion_id"], "name": c.get("name") or "Criterion", "rating": c["rating"],
        "quote": (_quotes(c, 1) or [""])[0]} for c in strong[:limit]]


CHECK_QUESTIONS = {
    ("cgpa", "unknown"): ("not_stated", "CGPA not stated on the resume", "What was your final CGPA, and on what scale was it graded?",
        "Ask for the academic transcript if it was not in the documents."),
    ("cgpa", "not_met"): ("below", "CGPA below the minimum", "Can you walk me through your academic results? Have you studied further since?",
        "Note any later qualification that may matter more for this role."),
    ("experience", "unknown"): ("not_stated", "Years of experience unclear", "How many years have you worked in this field, and in which roles?",
        "Check the dates of each role against the minimum."),
    ("experience", "not_met"): ("below", "Experience below the minimum",
        "Besides the roles on your resume, have you done other work in this area, such as freelance work or projects?",
        "Listen for hands-on work the resume did not count."),
}


def confirm_items(view):
    """What the interviewer should confirm: open minimum checks, unmet or unclear eligibility answers, answers the
    resume contradicts, and criteria the resume says nothing about. Each comes with a ready-made question."""
    items = []
    for check in view.get("resume_checks") or []:
        found = CHECK_QUESTIONS.get((check.get("check"), check.get("state")))
        if found:
            state, title, question, note = found
            items.append({"kind": check["check"], "state": state, "title": title, "required": check.get("requirement") or "",
                "found": check.get("found") or "", "question": question, "note": note})
    current = (view.get("eligibility") or {}).get("current") or {}
    rules = {rule.get("rule_id"): rule for rule in current.get("rules") or []}
    if current.get("basis") == "candidate_reported":
        for rule in current.get("rules") or []:
            if rule.get("state") not in {"not_met", "unknown"}:
                continue
            asked = next((q for q in rule.get("questions") or [] if q.get("answer") != "yes"), None) or {}
            answer = {"no": "No", "need_to_discuss": "Need to discuss"}.get(asked.get("answer"), "Not answered")
            items.append({"kind": "eligibility", "state": "declined" if rule["state"] == "not_met" else "unclear",
                "title": rule.get("name") or "Eligibility requirement", "required": rule.get("requirement") or "",
                "found": f"Answered: {answer}" + (f" · \"{asked['note']}\"" if asked.get("note") else ""),
                "question": f"On \"{asked.get('question') or rule.get('requirement')}\", can you tell us more about your situation?",
                "note": "Candidate-reported answer; confirm it before any decision."})
    for issue in ((view.get("quality") or {}).get("issues") or []):
        if issue.get("kind") != "answer_contradiction":
            continue
        rule = rules.get(issue.get("rule_id")) or {}
        items.append({"kind": "contradiction", "state": "contradicted", "title": f"{rule.get('name') or 'Application answer'}: resume differs",
            "required": rule.get("requirement") or "", "found": issue.get("summary") or "",
            "question": "Your application answer and your resume seem to differ here. Can you help us understand?",
            "note": "Ask neutrally; there may be a simple explanation."})
    for c in _assessed(view.get("calculation")):
        if _unmentioned(c):
            items.append({"kind": "criterion", "state": "no_evidence", "title": f"{c.get('name') or 'Criterion'}: not on the resume",
                "required": (c.get("description") or "")[:300], "found": "Nothing on the resume shows this",
                "question": f"Your resume doesn't mention \"{c.get('name') or 'this area'}\". What experience do you have here? Please share one example.",
                "note": "If they have some, ask what they did themselves and what came of it."})
    return items


def _role_questions(db, row, application, screening, level=""):
    """The technical question bank of the vacancy, as the interview asks it (as it was when it started, once it has;
    see interview_competencies.state_for); before it has questions, the vacancy's
    saved interview questions for the configuration the candidate was screened against. When screening placed the
    candidate at a level, only that level's questions (and any without a level) are given: the candidate is
    interviewed at their own level, so the sheet shows no other level's questions. An interview held before snapshots
    were kept shows the technical questions its feedback form was given, the same ones the interviewers rate."""
    def own(questions):
        return [q for q in questions if not level or not q.get("level") or q.get("level") == level]
    state = competencies.state_for(db, row) if row is not None else None
    if state is None and row is not None and (asked := _asked(db, row)):
        return own(asked)
    if bank := interview_questions.for_prep(db, application.vacancy_id, state):
        return own(bank)
    if screening is None:
        return []
    saved = next((row for row in drafting_store.sets_for(db, screening.configuration_id) if row.saved_by and row.application_id is None), None)
    if saved is None:
        return []
    return own([{"question": q.get("question") or "", "topic": q.get("topic") or "", "level": q.get("level") or "",
        "purpose": q.get("purpose") or "", "look_for": list(q.get("expected_indicators") or [])[:6]}
        for q in (saved.data or {}).get("questions") or [] if q.get("question")])


def _asked(db, row):
    """The technical questions of the interview's feedback form, in the prep sheet's question shape."""
    form = store.feedback_form(db, row.id)
    return [{"question": item["question"], "topic": item.get("title") or "", "level": form.level, "purpose": "",
             "look_for": list(item.get("points") or [])[:6], "answer": item.get("answer") or "", "solution": item.get("solution") or "",
             "type": item.get("type") or "", "answer_levels": list(item.get("levels") or []), "red_flags": list(item.get("red_flags") or []),
             "follow_ups": list(item.get("follow_ups") or [])}
            for item in (form.items if form else None) or [] if item.get("section") == "technical" and item.get("question")]


def _job_view(job):
    return {"id": job.id, "status": job.status, "failure_reason": jobs.FAILURE_MESSAGES.get(job.failure_code)} if job else None


def _iq(db, application):
    record = application_policy.result(db, application, "iq")
    if record is None:
        return None
    result = record.result or {}
    return {"iq": result.get("iq"), "percentile": result.get("percentile")}


def _disc(db, application):
    try:
        described = disc_fit.describe(db, application)
    except Exception:  # noqa: BLE001 - the DISC panel is optional on the sheet; its own page shows any problem
        return None
    fit = (described or {}).get("fit")
    if not fit:
        return None
    return {"alignment": fit.get("alignment"), "considerations": fit.get("considerations") or [],
        "questions": (fit.get("interview_questions") or []) + (fit.get("strength_questions") or [])}


def _context(db, auth, interview_id):
    row, application, vacancy = interviews._interview(db, auth, interview_id)
    try:
        screening_view = review.view(db, auth, application.id)
    except (jobs.JobError, documents.DocumentError) as error:
        raise interviews.InterviewError(error.status, error.detail) from None
    screening = review_store.screening(db, screening_view["screening_result_id"]) if screening_view.get("screening_result_id") else None
    return row, application, vacancy, screening_view, screening


def view(db, auth, interview_id):
    row, application, vacancy, screening_view, screening = _context(db, auth, interview_id)
    name, _, _ = store.candidate(db, application)
    calculation = screening_view.get("calculation")
    gaps = gaps_from(calculation, screening_view.get("recommendation"))
    saved = store.prep(db, application.id)
    written = {g.get("criterion_id"): g.get("questions") or [] for g in (saved.gaps if saved else [])}
    for gap in gaps:
        gap["questions"] = written.get(gap["criterion_id"], [])
    job = job_store.get(db, saved.job_id) if saved and saved.job_id else None
    level = screening_view.get("level") or {}
    counted = screening_view.get("experience") or {}
    score = (calculation or {}).get("final_total")
    config = vacancy_store.configuration(db, application.vacancy_id, screening.configuration_id) if screening else None
    return {
        "interview": interviews.view(db, row, auth),
        "candidate": {"name": name or f"Application {application.id}", "application_id": application.id},
        "role": {"title": config.title if config else vacancy.title, "level": level.get("level") or ""},
        "glance": {"score": _number(score) if score is not None else None, "category": screening_view.get("category"),
            "relevant_years": counted.get("relevant_years"), "field_years": counted.get("field_years"),
            "iq": _iq(db, application), "disc": (_disc(db, application) or {}).get("alignment")},
        "gaps": gaps,
        "strengths": strengths_from(calculation),
        "confirm": confirm_items(screening_view),
        "role_questions": _role_questions(db, row, application, screening, level.get("level") or ""),
        "disc": _disc(db, application),
        "questions": {
            "available": configured(get_settings()) and bool(gaps) and screening is not None,
            "job": _job_view(job),
            "generated_at": display_datetime(saved.generated_at) if saved and saved.generated_at else None,
            "edited_at": display_datetime(saved.edited_at) if saved and saved.edited_at else None,
            "outdated": bool(saved and screening and saved.screening_result_id and saved.screening_result_id != screening.id),
        },
        "can_edit": vacancy.status != "archived",
    }


def enqueue(db, auth, interview_id, key=None):
    """Queue the AI follow-up questions for the current weak criteria. Re-pressing while one runs returns it."""
    row, application, vacancy, screening_view, screening = _context(db, auth, interview_id)
    interviews._writable(vacancy)
    gaps = gaps_from(screening_view.get("calculation"), screening_view.get("recommendation"))
    if screening is None or not gaps:
        raise interviews.InterviewError(409, "There are no weak criteria to write questions for.")
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        raise interviews.InterviewError(503, "AI is unavailable until the model is configured.")
    config = vacancy_store.configuration(db, application.vacancy_id, screening.configuration_id)
    if config is None:
        raise interviews.InterviewError(409, "The role details this candidate was screened against are unavailable.")
    saved = store.prep(db, application.id, lock=True)
    running = job_store.get(db, saved.job_id) if saved and saved.job_id else None
    if running and running.status in {"queued", "running"}:
        return view(db, auth, interview_id)
    snapshot = PrepSnapshot(application_id=application.id, screening_result_id=screening.id, configuration_id=config.id,
        source_revision=config.revision, role_title=config.title[:200], level=(screening_view.get("level") or {}).get("level") or "",
        round_name=row.round_name, gaps=[PrepGap(**{k: g[k] for k in ("criterion_id", "name", "description", "rating", "why", "quotes")})
            for g in gaps],
        model=settings.llm_model, base_url=settings.llm_base_url, temperature=settings.llm_temperature,
        max_tokens=min(settings.llm_max_tokens, 4000), timeout_seconds=settings.scorecard_timeout_seconds)
    payload = snapshot.model_dump(mode="json")
    job, created = job_store.insert_once(db, dict(requested_by_id=auth.user.id, vacancy_id=application.vacancy_id,
        application_id=application.id, task_type=TASK, payload=payload, payload_hash=jobs.digest(snapshot.model_dump_json()),
        idempotency_hash=jobs.digest(f"interview-prep:{application.id}:{key or uuid4().hex}"), status="queued", attempts=0,
        max_attempts=min(settings.job_max_attempts, 2), available_at=job_store.clock(db)))
    if job.deleted_at is not None or job.task_type != TASK or job.payload != payload:
        raise interviews.InterviewError(409, "That request key belongs to different work.")
    if saved is None:
        saved = store.add_prep(db, application_id=application.id, screening_result_id=screening.id, job_id=job.id, gaps=[])
    else:
        saved.job_id = job.id
    if created:
        audit.job_event(db, job, "job.enqueued")
    db.commit()
    return view(db, auth, interview_id)


def scope_valid(db, job):
    """Requested by HR or a hiring manager who can still see the vacancy; the job must be the application's current one."""
    user = job_store.user(db, job.requested_by_id)
    application = document_store.application(db, job.application_id)
    if user is None or application is None or application.vacancy_id != job.vacancy_id:
        return False
    if not role_names(db, user.id).intersection({"hr", "hiring_manager"}):
        return False
    saved = store.prep(db, application.id)
    if saved is None or saved.job_id != job.id:
        return False
    scoped = job_store.scoped_vacancy(db, user.id, job.vacancy_id)
    return scoped is not None and scoped.status != "archived"


def process(context, snapshot):
    context.check()
    return agent.run(context, snapshot)


def finish(db, job, raw):
    """Save the AI questions; questions staff added themselves for the same screening are kept beneath them."""
    snapshot = PrepSnapshot.model_validate(job.payload)
    result = PrepResult.model_validate(raw)
    saved = store.prep(db, snapshot.application_id, lock=True)
    if saved is None or saved.job_id != job.id or job.application_id != snapshot.application_id:
        raise ValueError("Interview prep scope mismatch")
    if result.application_id != snapshot.application_id or result.screening_result_id != snapshot.screening_result_id:
        raise ValueError("Interview prep provenance mismatch")
    output = agent.keep_known(result.output, snapshot)
    same = saved.screening_result_id == snapshot.screening_result_id
    own = {g["criterion_id"]: [q for q in g.get("questions") or [] if q.get("source") == "staff"] for g in (saved.gaps or [])} if same else {}
    written = {g.criterion_id: [{**q.model_dump(mode="json"), "source": "ai"} for q in g.questions] for g in output.gaps}
    saved.gaps = [{"criterion_id": gap.criterion_id, "questions": written.get(gap.criterion_id, []) + own.get(gap.criterion_id, [])}
        for gap in snapshot.gaps if gap.criterion_id in written or own.get(gap.criterion_id)]
    saved.screening_result_id = snapshot.screening_result_id
    saved.generated_at = datetime.now(UTC)
    return result.model_dump(mode="json")


def save(db, auth, interview_id, payload):
    """Staff edits: the questions under each current gap exactly as they were left on the sheet."""
    _, application, vacancy, screening_view, screening = _context(db, auth, interview_id)
    interviews._writable(vacancy)
    if screening is None:
        raise interviews.InterviewError(409, "This candidate has no screening to prepare from.")
    current = {g["criterion_id"] for g in gaps_from(screening_view.get("calculation"), screening_view.get("recommendation"))}
    unknown = [g.criterion_id for g in payload.gaps if g.criterion_id not in current]
    if unknown:
        raise interviews.InterviewError(409, "The weak criteria changed since this page was opened. Reload it and try again.")
    saved = store.prep(db, application.id, lock=True)
    gaps = [{"criterion_id": g.criterion_id, "questions": [q.model_dump(mode="json") for q in g.questions]} for g in payload.gaps if g.questions]
    if saved is None:
        saved = store.add_prep(db, application_id=application.id, screening_result_id=screening.id, job_id=None, gaps=gaps)
    else:
        saved.gaps, saved.screening_result_id = gaps, screening.id
    saved.edited_by_id, saved.edited_at = auth.user.id, datetime.now(UTC)
    audit.record(db, "interview.prep_edited", actor_id=auth.user.id, vacancy_id=application.vacancy_id, application_id=application.id)
    db.commit()
    return view(db, auth, interview_id)
