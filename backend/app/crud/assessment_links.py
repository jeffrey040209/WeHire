"""Assessment test link persistence; callers own validation and transactions."""
from sqlalchemy import func, select

from app.models import AssessmentLink


def statement(q):
    query = select(AssessmentLink).where(AssessmentLink.kind == "iq")
    if q:
        pattern = f"%{q.lower()}%"
        query = query.where(func.lower(AssessmentLink.name).like(pattern) | func.lower(AssessmentLink.url).like(pattern))
    return query


def active(db):
    return list(db.scalars(select(AssessmentLink).where(AssessmentLink.kind == "iq").order_by(AssessmentLink.id)))


def conflict(db, kind, name, url, exclude_id=None):
    """An active link of the same kind already using this name or URL."""
    query = select(AssessmentLink.id).where(AssessmentLink.kind == kind,
        (func.lower(AssessmentLink.name) == name.lower()) | (AssessmentLink.url == url))
    if exclude_id is not None:
        query = query.where(AssessmentLink.id != exclude_id)
    return db.scalar(query.limit(1)) is not None


def named(db, kind, name):
    return db.scalar(select(AssessmentLink.id).where(AssessmentLink.kind == kind, AssessmentLink.name == name).limit(1)) is not None


def active_count(db):
    return db.scalar(select(func.count()).select_from(AssessmentLink).where(AssessmentLink.kind == "iq"))
