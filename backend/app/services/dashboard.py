"""Staff permission checks and explicit metric period definitions."""

from datetime import datetime, time, timedelta, UTC
from zoneinfo import ZoneInfo
from app.core.security import role_names
from app.crud import dashboard as store, jobs as job_store
from app.services import jobs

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
    return {
        **result,
        "start_date": str(start),
        "end_date": str(end),
        "timezone": "Asia/Kuala_Lumpur",
        "scope": "Active (approved) vacancies in current staff assignments; drafts awaiting approval exclude archived vacancies. Application charts use submission dates; job counts use job creation dates, and failed jobs count only when no later run of the same task succeeded. Vacancy counts are current totals.",
        "by_vacancy_limit": 12,
        "generated_at": datetime.now(UTC).isoformat(),
    }
