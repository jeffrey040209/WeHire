"""Staff permission checks and explicit metric period definitions."""

from datetime import datetime, time, timedelta, UTC
from zoneinfo import ZoneInfo
from app.core.security import role_names
from app.crud import dashboard as store, jobs as job_store
from app.crud.interviews import candidate
from app.services import interview_feedback, jobs

UPCOMING_DAYS = 7

ZONE = ZoneInfo("Asia/Kuala_Lumpur")


def staff(db, user_id):
    if job_store.user(db, user_id) is None or not role_names(db, user_id).intersection(
        {"hr", "hiring_manager"}
    ):
        raise jobs.JobError(403, "Staff access required")


def vacancy(db, user_id, identifier):
    staff(db, user_id)
    rows = store.vacancies(db, user_id, identifier)
    if not rows:
        raise jobs.JobError(404, "Vacancy not found")
    return rows[0]


def metrics(db, user_id, request):
    staff(db, user_id)
    if request.vacancy_id is not None:
        vacancy(db, user_id, request.vacancy_id)
        if not store.is_active(db, user_id, request.vacancy_id):
            raise jobs.JobError(404, "Vacancy is not active")
    end = request.end_date or datetime.now(ZONE).date()
    start = request.start_date or end - timedelta(days=29)
    if not 0 <= (end - start).days <= 365:
        raise jobs.JobError(422, "Choose an ordered date range up to 366 days")
    low = datetime.combine(start, time.min, ZONE).astimezone(UTC)
    high = datetime.combine(end + timedelta(days=1), time.min, ZONE).astimezone(UTC)
    result = store.metrics(db, user_id, low, high, request.vacancy_id)
    now = datetime.now(UTC)
    return {
        **result,
        "funnel": funnel(db, user_id, low, high, request.vacancy_id, result["applications"], now),
        "upcoming": upcoming(db, user_id, request.vacancy_id, now),
        "start_date": str(start),
        "end_date": str(end),
        "timezone": "Asia/Kuala_Lumpur",
        "scope": "Active (approved) vacancies in current staff assignments; drafts awaiting approval exclude archived vacancies. Application charts use submission dates; job counts use job creation dates, and failed jobs count only when no later run of the same task succeeded. Vacancy counts are current totals.",
        "by_vacancy_limit": 12,
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _ends(row):
    return _aware(row.starts_at) + timedelta(seconds=row.duration_seconds)


def funnel(db, user_id, low, high, identifier, applications, now):
    """How far the period's applications got. Each step counts applications that reached it, so a candidate rejected
    after an interview still counts as shortlisted and interviewed, and a declined offer still counts as sent. Feedback
    is complete when every hiring manager on every held interview has submitted (or, when only HR was on the panel,
    once the round's decision is recorded). Hired is an accepted offer."""
    shortlisted, rows, offers = store.funnel_rows(db, user_id, low, high, identifier)
    scheduled = {row.application_id for row in rows}
    held_rows = [row for row in rows if _ends(row) <= now]
    progress = interview_feedback.progress(db, held_rows)
    held, outstanding = set(), set()
    for row in held_rows:
        held.add(row.application_id)
        done = progress.get(row.id, {})
        # With no hiring manager on the panel (HR only views), the round is complete once its decision is recorded.
        if (done.get("submitted", 0) < done["total"]) if done.get("total") else not done.get("decision"):
            outstanding.add(row.application_id)
    return [
        {"key": "applications", "label": "Applications", "count": applications},
        {"key": "shortlisted", "label": "Shortlisted", "count": len(shortlisted | scheduled)},
        {"key": "scheduled", "label": "Interview scheduled", "count": len(scheduled)},
        {"key": "held", "label": "Interview held", "count": len(held)},
        {"key": "feedback", "label": "Feedback complete", "count": len(held - outstanding)},
        {"key": "offer", "label": "Offer sent", "count": len(offers)},
        {"key": "hired", "label": "Hired", "count": sum(status == "accepted" for status in offers.values())},
    ]


def upcoming(db, user_id, identifier, now):
    """Interviews still to come, or under way, in the next week, for the dashboard's Next interview card."""
    # The longest interview is 8 hours, so one that started earlier than that has ended.
    rows = store.upcoming(db, user_id, now - timedelta(hours=8), now + timedelta(days=UPCOMING_DAYS), identifier)
    items = []
    for row, application, vacancy in rows:
        if _ends(row) <= now:
            continue
        name, _, _ = candidate(db, application)
        items.append({"id": row.id, "application_id": row.application_id, "vacancy_id": vacancy.id,
            "vacancy_title": vacancy.title, "candidate_name": name, "round_name": row.round_name,
            "starts_at": _aware(row.starts_at).isoformat(), "duration_seconds": row.duration_seconds,
            "duration_minutes": row.duration_minutes,
            "mode": row.mode, "meeting_link": row.meeting_link, "location": row.location,
            "invite_sent": row.pending_email != "invite",
            "documents": {"needed": len(row.documents or []), "received": row.documents_received_at is not None}})
    return items
