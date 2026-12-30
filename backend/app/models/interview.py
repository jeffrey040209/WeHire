"""Interviews for shortlisted applications, staff Google connections and email signatures.

An interview stays editable: rescheduling changes its row and leaves the email HR still has to send in
pending_email, so the candidate is never left with an old time. Audit events keep the history.

question_snapshot keeps the interview questions and competencies as they were when the interview started, taken
just before they first change after that (see interview_competencies.freeze_started), so a held interview's feedback
form and prep sheet show what was asked, never a later rewrite.
"""
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer, JSON, String, Text, UniqueConstraint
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
        CheckConstraint("duration_seconds = 10 OR (duration_seconds BETWEEN 900 AND 28800 AND duration_seconds % 60 = 0)",
                        name="interview_duration"),
        CheckConstraint("decision IS NULL OR decision IN ('next_round', 'offer', 'hold', 'reject')", name="interview_decision"),
        Index("ix_interviews_vacancy_starts", "vacancy_id", "starts_at"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    round_name: Mapped[str] = mapped_column(String(80))
    duration_seconds: Mapped[int] = mapped_column(Integer)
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
    question_snapshot: Mapped[dict | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(16), default="scheduled", server_default="scheduled")
    # The email the candidate has not been sent yet: the invite, an updated time, or the cancellation.
    pending_email: Mapped[str | None] = mapped_column(String(16))
    # Raised on every reschedule so calendar apps replace the earlier .ics instead of adding a second event.
    sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    calendar_event_id: Mapped[str | None] = mapped_column(String(1024))
    calendar_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    gmail_draft_id: Mapped[str | None] = mapped_column(String(200))
    gmail_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # What staff decided after this round: another round, an offer, hold or reject (hold and reject are also
    # recorded as the application's staff decision). Empty until decided.
    decision: Mapped[str | None] = mapped_column(String(16))
    decision_remark: Mapped[str | None] = mapped_column(Text)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), sort_order=899)
    invite_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
    documents_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=902)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=903)

    @property
    def duration_minutes(self) -> int | float:
        """Keep the existing minute-based API field for older clients."""
        minutes, seconds = divmod(self.duration_seconds, 60)
        return self.duration_seconds / 60 if seconds else minutes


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


class InterviewCompetencies(SoftDeleteMixin, Base):
    """What the behavioural interview rates for one vacancy, kept apart from the resume scorecard.

    competencies: [{"key", "name", "description", "question"}]: copied from the company defaults, edited per
    vacancy; the behavioural feedback form rates these. Keys stay the same when a competency is renamed, so
    feedback keeps pointing at it. Any edit sets status back to draft until staff approve it again. technical held
    AI-drafted technical criteria, which the question bank replaced; old values are kept only to label questions
    written from them.
    """
    __tablename__ = "interview_competencies"
    __table_args__ = (CheckConstraint("status IN ('draft', 'approved')", name="interview_competency_status"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), unique=True)
    technical: Mapped[list] = mapped_column(JSONType)
    competencies: Mapped[list] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)


class AppSetting(SoftDeleteMixin, Base):
    """Company-wide settings HR edits in Administration, one JSON value per key (e.g. interview.competencies)."""
    __tablename__ = "app_settings"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    value: Mapped[dict | list] = mapped_column(JSONType)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class InterviewQuestionBank(SoftDeleteMixin, Base):
    """The technical interview questions of one level, the same for every candidate at that level.

    One row per (vacancy, level); level is "" on a one-level vacancy. questions: [{"key", "type",
    "question", "answer", "key_points": [...], "answer_levels": [4 texts, for ratings 1-4], "red_flags": [...],
    "follow_ups": [...], "source": "ai" | "staff", "skill", "solution"}]. skill labels what the question tests.
    One AI call writes a level's questions from the role and its approved scorecard criteria when staff press
    Write questions, the coding question in coding_language when staff set one; staff then edit, delete or add
    questions.
    """
    __tablename__ = "interview_question_banks"
    __table_args__ = (UniqueConstraint("vacancy_id", "level", name="uq_interview_question_bank_level"),
        CheckConstraint("coding_difficulty IN ('', 'easy', 'medium', 'hard')", name="coding_difficulty"))
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    level: Mapped[str] = mapped_column(String(16), default="", server_default="")
    questions: Mapped[list] = mapped_column(JSONType)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"))
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # The language of this level's coding question ("" lets the AI choose one the role uses).
    coding_language: Mapped[str] = mapped_column(Text, default="", server_default="")
    # How hard its coding question is: easy, medium or hard ("" until staff choose; the level then sets it).
    coding_difficulty: Mapped[str] = mapped_column(String(8), default="", server_default="")


class InterviewFeedbackForm(SoftDeleteMixin, Base):
    """What one interview's feedback rates, fixed when staff choose it so every interviewer rates the same list.

    kind: technical (the question bank of the candidate's level), hr (the approved behavioural competencies) or
    both. items: [{"section": "technical" | "hr", "key", "title", "question", "type", "description", "answer",
    "solution", "points": [...], "levels": [4 texts, or none], "red_flags": [...], "follow_ups": [...]}], copied from
    the bank and the competencies so later edits there leave the form as rated. level is the candidate's level
    ("" on a one-level role).
    """
    __tablename__ = "interview_feedback_forms"
    __table_args__ = (CheckConstraint("kind IN ('technical', 'hr', 'both')", name="feedback_form_kind"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id", ondelete="RESTRICT"), unique=True)
    kind: Mapped[str] = mapped_column(String(16))
    level: Mapped[str] = mapped_column(String(16), default="", server_default="")
    items: Mapped[list] = mapped_column(JSONType)
    chosen_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class InterviewFeedback(SoftDeleteMixin, Base):
    """One interviewer's feedback on one interview, and the personal link that lets them fill it in without a login.

    interviewer_key is the interviewer's email in lower case, or "name:" and their name when the interview has no
    email for them; name, role and email are copied so the row still reads if the panel changes. answers: {item key:
    {"rating": 1-4 or null, "skipped": bool, "heard": [key point indexes], "note"}}; skipped means the question was
    not asked. via says who filled it in: the interviewer signed in (self), through the link (link), or staff for
    them (hr, with entered_by_id). Only the link's SHA-256 is kept, so a lost link is replaced, never shown again.
    """
    __tablename__ = "interview_feedback"
    __table_args__ = (
        UniqueConstraint("interview_id", "interviewer_key", name="uq_interview_feedback_interviewer"),
        CheckConstraint("status IN ('draft', 'submitted')", name="feedback_status"),
        CheckConstraint("recommendation IS NULL OR recommendation IN ('strong_no', 'no', 'yes', 'strong_yes')",
                        name="feedback_recommendation"),
        CheckConstraint("via IS NULL OR via IN ('self', 'link', 'hr')", name="feedback_via"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id", ondelete="RESTRICT"), index=True)
    interviewer_key: Mapped[str] = mapped_column(String(320))
    interviewer_name: Mapped[str] = mapped_column(String(80))
    interviewer_role: Mapped[str] = mapped_column(String(80), default="", server_default="")
    interviewer_email: Mapped[str | None] = mapped_column(String(254))
    answers: Mapped[dict] = mapped_column(JSONType)
    recommendation: Mapped[str | None] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    via: Mapped[str | None] = mapped_column(String(8))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    entered_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    link_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    link_created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    link_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=899)
    link_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
    link_emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=902)
