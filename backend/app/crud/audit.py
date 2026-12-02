"""Domain persistence helpers; callers own decisions and transactions."""
from app.models import AuditEvent


def build_auditevent(**values):
    return AuditEvent(**values)

def add_record(db, record):
    return db.add(record)
