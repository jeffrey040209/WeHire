"""Retained salary proposals, explicit review receipts and bounded external-tool accounting."""
from sqlalchemy import Integer, Identity, String, ForeignKey, JSON, UniqueConstraint, CheckConstraint, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.db.base import Base, SoftDeleteMixin

class ResearchToolBudget(SoftDeleteMixin, Base):
    __tablename__ = "research_tool_budgets"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), unique=True)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (CheckConstraint("reserved >= 0", name="research_budget_nonnegative"),)

class ResearchToolCall(SoftDeleteMixin, Base):
    __tablename__ = "research_tool_calls"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    search_number: Mapped[int] = mapped_column(Integer)
    tool: Mapped[str] = mapped_column(String(40))
    query: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(50))
    provider_request_id: Mapped[str | None] = mapped_column(String(200))
    reported_credits: Mapped[int | None] = mapped_column(Integer)
    data: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    __table_args__ = (UniqueConstraint("job_id", "attempt", "search_number", name="uq_research_tool_call"),)

class SalaryResearch(SoftDeleteMixin, Base):
    __tablename__ = "salary_research"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), index=True)
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))

class SalaryReview(SoftDeleteMixin, Base):
    __tablename__ = "salary_reviews"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    research_id: Mapped[int] = mapped_column(ForeignKey("salary_research.id", ondelete="RESTRICT"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(2000))
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    __table_args__ = (UniqueConstraint("research_id", "action", name="uq_salary_review_action"),
        CheckConstraint("action IN ('approve','dismiss','apply')", name="salary_review_action"))

@event.listens_for(Session, "before_flush")
def retain_salary_history(db, *_):
    for row in list(db.dirty) + list(db.deleted):
        if not inspect(row).persistent:
            continue
        if isinstance(row, (SalaryResearch, SalaryReview)) and (row in db.deleted or db.is_modified(row)):
            raise ValueError("Salary research/review history is immutable")
        if isinstance(row, ResearchToolCall) and (row in db.deleted or row.deleted_at is not None):
            raise ValueError("Research tool history cannot be deleted")
