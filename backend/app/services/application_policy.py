"""First submissions are final; reapplication creates a separate six-month attempt.

Built-in DISC and IQ results belong to the candidate rather than the role: an application without its own
result reuses the candidate's latest one from another role taken within six months of applying.
"""
from calendar import monthrange
from datetime import UTC
from app.crud import application_policy as store, disc, iq

REAPPLY_MONTHS = 6
REUSE_MONTHS = 6
REUSABLE = {"disc": disc, "iq": iq}


def shift_months(created_at, months):
    value = created_at.replace(tzinfo=UTC) if created_at.tzinfo is None else created_at.astimezone(UTC)
    month = value.month - 1 + months
    year, month = value.year + month // 12, month % 12 + 1
    return value.replace(year=year, month=month, day=min(value.day, monthrange(year, month)[1]))


def reapply_at(created_at):
    return shift_months(created_at, REAPPLY_MONTHS)


def reused(db, application, kind):
    """Another role's result standing in for this live application, which has never had one of its own."""
    store_ = REUSABLE[kind]
    if application.candidate_user_id is None or application.deleted_at is not None or store_.submission(db, application.id, include_deleted=True) is not None:
        return None
    return store_.reusable(db, application, shift_months(application.created_at, -REUSE_MONTHS))


def result(db, application, kind):
    """The application's own result, otherwise a reused one; an archived own result is not replaced."""
    return REUSABLE[kind].submission(db, application.id) or reused(db, application, kind)


def can_submit(db, application, kind):
    latest = store.latest_application(db, application.candidate_user_id, application.vacancy_id)
    return bool(latest and latest.id == application.id and not store.submitted(db, application.id, kind)
        and not (kind in REUSABLE and reused(db, application, kind)))
