"""Shared queue helpers for tests that claim the next job themselves."""
from sqlalchemy import select

from app.db.soft_delete import soft_delete
from app.models import ProcessingJob


def skip_indexing(db):
    """Resume extraction also queues candidate indexing, which runs independently of screening;
    keep it out of tests that claim the next screening job."""
    for job in db.scalars(select(ProcessingJob).where(ProcessingJob.task_type == "candidate.index", ProcessingJob.status == "queued")):
        soft_delete(db, job)
