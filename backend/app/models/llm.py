"""Retained per-request accounting; terminal calls and reported usage cannot be rewritten."""
from datetime import datetime
from sqlalchemy import JSON, BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Integer, String, UniqueConstraint, event, inspect, func
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.dialects.postgresql import JSONB
from app.db.base import Base, SoftDeleteMixin

SOURCE_FIELDS = ("job_id", "attempt", "agent_name", "call_number", "call_purpose", "parent_call_id",
    "configuration_id", "source_revision", "provider", "requested_model", "started_at")
RESPONSE_FIELDS = ("provider_request_id", "returned_model", "input_tokens", "output_tokens", "total_tokens",
    "response_received_at")


class LLMCall(SoftDeleteMixin, Base):
    __tablename__ = "llm_calls"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt", "agent_name", "call_number", name="uq_llm_call_identity"),
        CheckConstraint("attempt > 0 AND call_number > 0 AND source_revision > 0", name="llm_call_numbers"),
        CheckConstraint("(agent_name='staff_assistant' AND configuration_id IS NULL AND source_revision IS NULL) OR (agent_name='salary_research' AND (configuration_id IS NULL) = (source_revision IS NULL)) OR (agent_name NOT IN ('staff_assistant','salary_research') AND configuration_id IS NOT NULL AND source_revision IS NOT NULL)", name="llm_configuration_scope"),
        CheckConstraint("status IN ('started','received','completed','failed','interrupted')", name="llm_call_status"),
        CheckConstraint("validation_status IN ('pending','passed','failed','not_run')", name="llm_validation_status"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="llm_duration"),
        *[CheckConstraint(f"{c} IS NULL OR {c} >= 0", name=f"llm_{c}") for c in
          ("input_tokens","output_tokens","total_tokens")],
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    agent_name: Mapped[str] = mapped_column(String(100))
    call_number: Mapped[int] = mapped_column(Integer)
    call_purpose: Mapped[str] = mapped_column(String(32))
    parent_call_id: Mapped[int | None] = mapped_column(ForeignKey("llm_calls.id", ondelete="RESTRICT"))
    configuration_id: Mapped[int | None] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    source_revision: Mapped[int | None] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(32))
    requested_model: Mapped[str] = mapped_column(String(100))
    returned_model: Mapped[str | None] = mapped_column(String(200))
    provider_request_id: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="started", server_default="started")
    validation_status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    error_code: Mapped[str | None] = mapped_column(String(40))
    validation_errors: Mapped[list | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    total_tokens: Mapped[int | None] = mapped_column(BigInteger)
    # Value-free: exception class, allowlisted reason codes and code locations (app.workers.diagnostics).
    error_detail: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), sort_order=900)
    response_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=902)


@event.listens_for(Session, "before_flush")
def protect_calls(db, *_):
    for record in list(db.dirty) + list(db.deleted):
        if not isinstance(record, LLMCall) or not inspect(record).persistent:
            continue
        state=inspect(record)
        if record in db.deleted or record.deleted_at is not None:
            raise ValueError("LLM accounting history cannot be deleted")
        previous_status=state.attrs.status.history.deleted
        previous_status=previous_status[0] if previous_status else record.status
        if db.is_modified(record) and previous_status in {"completed","failed"}:
            raise ValueError("Terminal LLM calls are immutable")
        if any(state.attrs[key].history.has_changes() for key in SOURCE_FIELDS):
            raise ValueError("LLM call identity is immutable")
        received=state.attrs.response_received_at.history
        had_response=bool(received.deleted and received.deleted[0] is not None) or (not received.has_changes() and record.response_received_at is not None)
        if had_response and any(state.attrs[key].history.has_changes() for key in RESPONSE_FIELDS):
            raise ValueError("Reported LLM usage is immutable")


class LLMRunLog(SoftDeleteMixin, Base):
    """Developer debugging copy of one provider request and its raw response.

    Unlike llm_calls this holds prompts and candidate data, so it is never exposed through the API.
    The API key travels in a header and is never part of the stored request; inline images are
    replaced by a size placeholder.
    """
    __tablename__ = "llm_run_logs"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    llm_call_id: Mapped[int] = mapped_column(ForeignKey("llm_calls.id", ondelete="RESTRICT"), unique=True)
    # Copied from llm_calls so a row reads on its own (e.g. staff_assistant, matching, resume_ocr).
    agent_name: Mapped[str] = mapped_column(String(100))
    http_status: Mapped[int | None] = mapped_column(Integer)
    # Provider failure detail (e.g. timeout, invalid_tool_calls) when the request did not succeed.
    error: Mapped[str | None] = mapped_column(String(40))
    request_payload: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    response_payload: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
