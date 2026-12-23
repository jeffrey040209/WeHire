"""Interviews for shortlisted applications, staff Google connections and email signatures.

An interview stays editable: rescheduling changes its row and leaves the email HR still has to send in
pending_email, so the candidate is never left with an old time. Audit events keep the history.
"""
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

JSONType = JSON().with_variant(JSONB, "postgresql")


class Interview(SoftDeleteMixin, Base):
    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint("mode IN ('online', 'in_person')", name="interview_mode"),
        CheckConstraint("status IN ('scheduled', 'cancelled')", name="interview_status"),
        CheckConstraint("pending_email IS NULL OR pending_email IN ('invite', 'reschedule', 'cancel')", name="interview_pending_email"),
        CheckConstraint("duration_minutes BETWEEN 15 AND 480", name="interview_duration"),
        Index("ix_interviews_vacancy_starts", "vacancy_id", "starts_at"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    round_name: Mapped[str] = mapped_column(String(80))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(16))
    meeting_link: Mapped[str | None] = mapped_column(String(500))
    location: Mapped[str | None] = mapped_column(String(300))
    # [{"name", "role", "email"}]: shown in the email as "1. Denny - Hiring Manager"; emails get the calendar invite.
    interviewers: Mapped[list] = mapped_column(JSONType)
    documents: Mapped[list] = mapped_column(JSONType)
    documents_due: Mapped[date | None] = mapped_column(Date)
    additional_info: Mapped[str] = mapped_column(Text, default="", server_default="")
    preparation: Mapped[list] = mapped_column(JSONType)
    agenda: Mapped[list] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(16), default="scheduled", server_default="scheduled")
    # The email the candidate has not been sent yet: the invite, an updated time, or the cancellation.
    pending_email: Mapped[str | None] = mapped_column(String(16))
    # Raised on every reschedule so calendar apps replace the earlier .ics instead of adding a second event.
    sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    calendar_event_id: Mapped[str | None] = mapped_column(String(1024))
    calendar_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    gmail_draft_id: Mapped[str | None] = mapped_column(String(200))
    gmail_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), sort_order=899)
    invite_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
    documents_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=902)


class GoogleConnection(SoftDeleteMixin, Base):
    """One staff member's consent for WeHire to create Gmail drafts and Calendar events in their account."""
    __tablename__ = "google_connections"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    # One row per user, reused (and undeleted) on reconnect.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True)
    google_email: Mapped[str] = mapped_column(String(254))
    # Encrypted with GOOGLE_TOKEN_KEY; never returned by the API or logged.
    refresh_token: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(String(1000))


class StaffSignature(SoftDeleteMixin, Base):
    """The sign-off under interview emails: name, job title and mobile number."""
    __tablename__ = "staff_signatures"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(120), default="", server_default="")
    phone: Mapped[str] = mapped_column(String(40), default="", server_default="")


class InterviewPrep(SoftDeleteMixin, Base):
    """Follow-up questions for one application's weakest criteria, shown on the interview prep sheet.

    One row per application: the AI writes the questions once (job_id), staff may edit or add their own, and
    "write again" replaces the AI ones. screening_result_id is the screening the gaps were taken from, so a
    newer screening shows the questions as out of date instead of silently mixing criteria.
    """
    __tablename__ = "interview_preps"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), unique=True)
    screening_result_id: Mapped[int | None] = mapped_column(ForeignKey("screening_results.id", ondelete="RESTRICT"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"))
    # [{"criterion_id", "questions": [{"question", "look_for", "source": "ai" | "staff"}]}]
    gaps: Mapped[list] = mapped_column(JSONType)
    edited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=899)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
