"""Salary domain persistence. Services own commits and authorisation."""
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from app.models.salary import SalaryResearch, SalaryReview, ResearchToolCall, ResearchToolBudget
from app.models.workflow import ProcessingJob

def recent(db, vacancy_id, configuration_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.task_type == "salary.research", ProcessingJob.payload["configuration_id"].as_integer() == configuration_id)
        .order_by(ProcessingJob.id.desc()).limit(30)))

def research(db, job_id):
    return db.scalar(select(SalaryResearch).where(SalaryResearch.job_id == job_id))

def reviews(db, research_id):
    return list(db.scalars(select(SalaryReview).where(SalaryReview.research_id == research_id).order_by(SalaryReview.id)))

def add_research(db, **values):
    row = SalaryResearch(**values); db.add(row); db.flush(); return row

def add_review(db, **values):
    row = SalaryReview(**values); db.add(row); db.flush(); return row

def calls(db, job_id):
    return list(db.scalars(select(ResearchToolCall).where(ResearchToolCall.job_id == job_id).order_by(ResearchToolCall.id)))

def cached_search(db, job_id, number, query):
    return db.scalar(select(ResearchToolCall).where(ResearchToolCall.job_id == job_id,
        ResearchToolCall.search_number == number, ResearchToolCall.query == query,
        ResearchToolCall.status == "completed").order_by(ResearchToolCall.id).limit(1))

def reserve(db, month, limit, **values):
    db.execute(insert(ResearchToolBudget).values(month=month, reserved=0).on_conflict_do_nothing(index_elements=["month"]))
    changed = db.execute(update(ResearchToolBudget).where(ResearchToolBudget.month == month,
        ResearchToolBudget.reserved < limit).values(reserved=ResearchToolBudget.reserved + 1))
    if not changed.rowcount: return None
    row = ResearchToolCall(**values); db.add(row); db.flush(); return row

def finish_tool(db, identifier, **values):
    row = db.scalar(select(ResearchToolCall).where(ResearchToolCall.id == identifier).with_for_update())
    if row and row.status == "started":
        for key, value in values.items(): setattr(row, key, value)
    return row


def active(db, vacancy_id, configuration_id):
    return db.scalar(select(ProcessingJob).where(
        ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.task_type == "salary.research",
        ProcessingJob.payload["configuration_id"].as_integer() == configuration_id,
        ProcessingJob.status.in_(["queued", "running"]),
        ProcessingJob.deleted_at.is_(None)).order_by(ProcessingJob.id.desc()).limit(1))


def active_market(db, user_id):
    return db.scalar(select(ProcessingJob).where(
        ProcessingJob.requested_by_id == user_id,
        ProcessingJob.task_type == "salary.market",
        ProcessingJob.status.in_(["queued", "running"]),
        ProcessingJob.deleted_at.is_(None)).order_by(ProcessingJob.id.desc()).limit(1))
