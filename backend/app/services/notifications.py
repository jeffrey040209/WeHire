"""New-application notifications for staff: candidate applications on the vacancies they are assigned to."""
from datetime import timedelta

from sqlalchemy import func, select

from app.core.security import now
from app.models import Application, StaffNotificationState, User, Vacancy, VacancyAssignment, VacancyLifecycle

# Before a staff member first opens the bell, only the last week's applications count as new.
FIRST_LOOK = timedelta(days=7)


def scope(user_id):
    """Candidate-portal applications (not staff uploads) on assigned, non-archived vacancies."""
    assigned = select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)
    archived = select(VacancyLifecycle.vacancy_id).where(VacancyLifecycle.status == "archived")
    return (Application.vacancy_id.in_(assigned), Application.vacancy_id.not_in(archived),
            Application.candidate_user_id.is_not(None))


def state(db, user_id):
    return db.scalar(select(StaffNotificationState).where(StaffNotificationState.user_id == user_id))


def feed(db, user_id, limit):
    record = state(db, user_id)
    is_new = (Application.id > record.applications_seen_id) if record else (Application.created_at >= now() - FIRST_LOOK)
    unread = db.scalar(select(func.count()).select_from(Application).where(*scope(user_id), is_new))
    rows = db.execute(select(Application.id, Application.vacancy_id, Application.created_at, Vacancy.title, User.email,
            User.first_name, User.last_name,
            is_new.label("new"))
        .join(Vacancy, Vacancy.id == Application.vacancy_id).join(User, User.id == Application.candidate_user_id)
        .where(*scope(user_id)).order_by(Application.id.desc()).limit(limit)).all()
    return {"unread": unread, "items": [{
        "application_id": row.id, "vacancy_id": row.vacancy_id, "vacancy_title": row.title,
        "candidate": " ".join(p for p in (row.first_name, row.last_name) if p) or row.email, "created_at": row.created_at.isoformat(), "new": bool(row.new),
    } for row in rows]}


def mark_seen(db, user_id, last_id):
    """Everything up to last_id (the newest application the staff member was shown) is seen."""
    newest = db.scalar(select(func.max(Application.id)).execution_options(include_deleted=True)) or 0
    last_id = min(last_id, newest)
    record = state(db, user_id)
    if record is None:
        db.add(StaffNotificationState(user_id=user_id, applications_seen_id=last_id))
    elif last_id > record.applications_seen_id:
        record.applications_seen_id = last_id
    db.commit()
    return feed(db, user_id, 0)["unread"]
