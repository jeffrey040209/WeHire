"""First submissions are final; reapplication creates a separate six-month attempt."""
from calendar import monthrange
from datetime import UTC
from app.crud import application_policy as store


def reapply_at(created_at):
    value = created_at.replace(tzinfo=UTC) if created_at.tzinfo is None else created_at.astimezone(UTC)
    month = value.month - 1 + 6
    year, month = value.year + month // 12, month % 12 + 1
    return value.replace(year=year, month=month, day=min(value.day, monthrange(year, month)[1]))


def can_submit(db, application, kind):
    latest = store.latest_application(db, application.candidate_user_id, application.vacancy_id)
    return bool(latest and latest.id == application.id and not store.submitted(db, application.id, kind))
