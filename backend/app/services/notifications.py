"""In-app notifications for staff, on the vacancies they are assigned to:

- application: a candidate applied through the portal (staff uploads do not notify);
- interview: an interview you organised or sit on starts within a day;
- feedback: someone else submitted panel feedback;
- decision: someone else shortlisted, held or rejected a candidate.

New applications are tracked by ID (applications_seen_id); the other kinds by time (seen_at). Kinds a person turned
off in Settings are left out of the list and the count.
"""
from datetime import timedelta

from sqlalchemy import func, select

from app.core.security import aware, now
from app.models import (Application, Interview, InterviewFeedback, ScreeningDecision, StaffNotificationState, User,
                        Vacancy, VacancyAssignment, VacancyLifecycle)

KINDS = ("application", "interview", "feedback", "decision")
# Before a staff member first opens the bell, only the last week counts as new.
FIRST_LOOK = timedelta(days=7)
REMINDER = timedelta(hours=24)
OUTCOME = {"shortlist": "shortlisted", "hold": "put on hold", "reject": "rejected"}


def scope(user_id):
    """Candidate-portal applications (not staff uploads) on assigned, non-archived vacancies."""
    return (*_assigned(user_id), Application.candidate_user_id.is_not(None))


def _assigned(user_id):
    assigned = select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)
    archived = select(VacancyLifecycle.vacancy_id).where(VacancyLifecycle.status == "archived")
    return Application.vacancy_id.in_(assigned), Application.vacancy_id.not_in(archived)


def state(db, user_id):
    return db.scalar(select(StaffNotificationState).where(StaffNotificationState.user_id == user_id))


def muted(db, user_id):
    record = state(db, user_id)
    return [kind for kind in KINDS if record and kind in (record.muted or [])]


def set_muted(db, user_id, kinds):
    record = state(db, user_id)
    chosen = [kind for kind in KINDS if kind in set(kinds)]
    if record is None:
        db.add(StaffNotificationState(user_id=user_id, muted=chosen, seen_at=now()))
    else:
        record.muted = chosen
    db.commit()
    return chosen


def _candidate(first, last, email, external):
    return " ".join(p for p in (first, last) if p) or external or email or "A candidate"


def _person():
    """Columns naming the candidate behind an application, joined from the account when there is one."""
    return User.first_name, User.last_name, User.email, Application.external_name


def _applications(db, user_id, record, limit):
    is_new = (Application.id > record.applications_seen_id) if record else (Application.created_at >= now() - FIRST_LOOK)
    unread = db.scalar(select(func.count()).select_from(Application).where(*scope(user_id), is_new))
    rows = db.execute(select(Application.id, Application.vacancy_id, Application.created_at, Vacancy.title, *_person(),
                             is_new.label("new"))
        .join(Vacancy, Vacancy.id == Application.vacancy_id).join(User, User.id == Application.candidate_user_id)
        .where(*scope(user_id)).order_by(Application.id.desc()).limit(limit)).all()
    items = [{"kind": "application", "key": f"application:{row.id}", "application_id": row.id, "vacancy_id": row.vacancy_id,
              "vacancy_title": row.title, "candidate": _candidate(row.first_name, row.last_name, row.email, row.external_name),
              "text": f"Applied for {row.title}", "created_at": aware(row.created_at).isoformat(), "new": bool(row.new)}
             for row in rows]
    return unread, items


def _decisions(db, user_id, since, limit):
    base = (select(ScreeningDecision.id, ScreeningDecision.outcome, ScreeningDecision.actor_id, ScreeningDecision.created_at,
                   Application.id.label("application_id"), Application.vacancy_id, Vacancy.title, *_person())
            .join(Application, Application.id == ScreeningDecision.application_id)
            .join(Vacancy, Vacancy.id == Application.vacancy_id).outerjoin(User, User.id == Application.candidate_user_id)
            .where(*_assigned(user_id), ScreeningDecision.actor_id != user_id, ScreeningDecision.outcome.in_(OUTCOME)))
    unread = db.scalar(select(func.count()).select_from(base.where(ScreeningDecision.created_at > since).subquery()))
    rows = db.execute(base.order_by(ScreeningDecision.created_at.desc()).limit(limit)).all()
    actors = _names(db, [row.actor_id for row in rows])
    return unread, [{"kind": "decision", "key": f"decision:{row.id}", "application_id": row.application_id,
                     "vacancy_id": row.vacancy_id, "vacancy_title": row.title,
                     "candidate": _candidate(row.first_name, row.last_name, row.email, row.external_name),
                     "text": f"{actors.get(row.actor_id, 'A colleague')} {OUTCOME[row.outcome]} them for {row.title}",
                     "created_at": aware(row.created_at).isoformat(), "new": aware(row.created_at) > since} for row in rows]


def _names(db, user_ids):
    ids = {i for i in user_ids or () if i}
    if not ids:
        return {}
    rows = db.execute(select(User.id, User.first_name, User.last_name, User.email).where(User.id.in_(ids))).all()
    return {row.id: " ".join(p for p in (row.first_name, row.last_name) if p) or row.email for row in rows}


def _feedback(db, user_id, since, limit):
    base = (select(InterviewFeedback.id, InterviewFeedback.interviewer_name, InterviewFeedback.submitted_at,
                   Interview.id.label("interview_id"), Interview.round_name, Application.id.label("application_id"), Application.vacancy_id, Vacancy.title, *_person())
            .join(Interview, Interview.id == InterviewFeedback.interview_id)
            .join(Application, Application.id == Interview.application_id)
            .join(Vacancy, Vacancy.id == Application.vacancy_id).outerjoin(User, User.id == Application.candidate_user_id)
            .where(*_assigned(user_id), InterviewFeedback.status == "submitted", InterviewFeedback.submitted_at.is_not(None),
                   (InterviewFeedback.user_id.is_(None)) | (InterviewFeedback.user_id != user_id)))
    unread = db.scalar(select(func.count()).select_from(base.where(InterviewFeedback.submitted_at > since).subquery()))
    rows = db.execute(base.order_by(InterviewFeedback.submitted_at.desc()).limit(limit)).all()
    return unread, [{"kind": "feedback", "key": f"feedback:{row.id}", "application_id": row.application_id, "interview_id": row.interview_id,
                     "vacancy_id": row.vacancy_id, "vacancy_title": row.title,
                     "candidate": _candidate(row.first_name, row.last_name, row.email, row.external_name),
                     "text": f"{row.interviewer_name} submitted feedback for the {row.round_name} interview",
                     "created_at": aware(row.submitted_at).isoformat(), "new": aware(row.submitted_at) > since} for row in rows]


def _interviews(db, user_id, since, limit):
    """Scheduled interviews starting within a day that this person organised or sits on. Each reminder is dated a day
    before the start (or when the interview was booked, if later), so it turns up once and stays until it starts."""
    current = now()
    email = (db.scalar(select(User.email).where(User.id == user_id)) or "").lower()
    rows = db.execute(select(Interview.id, Interview.created_by_id, Interview.interviewers, Interview.round_name,
                             Interview.starts_at, Interview.created_at, Application.id.label("application_id"),
                             Application.vacancy_id, Vacancy.title, *_person())
        .join(Application, Application.id == Interview.application_id)
        .join(Vacancy, Vacancy.id == Application.vacancy_id).outerjoin(User, User.id == Application.candidate_user_id)
        .where(*_assigned(user_id), Interview.status == "scheduled", Interview.starts_at > current,
               Interview.starts_at <= current + REMINDER)).all()
    items = []
    for row in rows:
        panel = {str(p.get("email") or "").lower() for p in row.interviewers or [] if isinstance(p, dict)}
        if row.created_by_id != user_id and email not in panel:
            continue
        at = max(aware(row.starts_at) - REMINDER, aware(row.created_at))
        items.append({"kind": "interview", "key": f"interview:{row.id}", "application_id": row.application_id, "interview_id": row.id,
                      "vacancy_id": row.vacancy_id, "vacancy_title": row.title, "starts_at": aware(row.starts_at).isoformat(),
                      "candidate": _candidate(row.first_name, row.last_name, row.email, row.external_name),
                      "text": f"{row.round_name} interview for {row.title}", "created_at": at.isoformat(), "new": at > since})
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return sum(item["new"] for item in items), items[:limit]


def feed(db, user_id, limit):
    record = state(db, user_id)
    off = set(record.muted or []) if record else set()
    since = aware(record.seen_at) if record and record.seen_at else now() - FIRST_LOOK
    sources = {"application": lambda: _applications(db, user_id, record, limit),
               "decision": lambda: _decisions(db, user_id, since, limit),
               "feedback": lambda: _feedback(db, user_id, since, limit),
               "interview": lambda: _interviews(db, user_id, since, limit)}
    unread, items = 0, []
    for kind in KINDS:
        if kind in off:
            continue
        count, found = sources[kind]()
        unread += count
        items += found
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {"unread": unread, "items": items[:limit], "muted": sorted(off)}


def mark_seen(db, user_id, last_id=0, seen_at=None):
    """Everything the staff member was shown is seen: applications up to last_id, other kinds up to seen_at."""
    newest = db.scalar(select(func.max(Application.id)).execution_options(include_deleted=True)) or 0
    last_id = min(last_id, newest)
    seen_at = min(aware(seen_at), now()) if seen_at else None
    record = state(db, user_id)
    if record is None:
        db.add(StaffNotificationState(user_id=user_id, applications_seen_id=last_id, seen_at=seen_at))
    else:
        if last_id > record.applications_seen_id:
            record.applications_seen_id = last_id
        if seen_at and (record.seen_at is None or seen_at > aware(record.seen_at)):
            record.seen_at = seen_at
    db.commit()
    return feed(db, user_id, 0)["unread"]
