"""Job offers: what HR offered a chosen candidate, the email that carried it, and the candidate's answer.

One live offer per application. HR records the salary and start date the candidate agreed to (they are not
checked against the salary research band, which only guides the vacancy's advertised range). The offer email
follows the company format and is sent by a person from their own Gmail, or copied and marked as sent.
status: draft -> sent -> accepted or declined. Accepted is "hired" on the Pipeline; declined is also saved as the
application's reject decision, so every list agrees.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer, JSON, LargeBinary, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

JSONType = JSON().with_variant(JSONB, "postgresql")


class Offer(SoftDeleteMixin, Base):
    __tablename__ = "offers"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'sent', 'accepted', 'declined')", name="offer_status"),
        CheckConstraint("salary_period IN ('month', 'year')", name="offer_salary_period"),
        CheckConstraint("salary IS NULL OR salary >= 0", name="offer_salary"),
        # One live offer per application.
        Index("uq_offers_live_application", "application_id", unique=True, postgresql_where=text("deleted_at IS NULL"),
              sqlite_where=text("deleted_at IS NULL")),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    # The job title in the email; starts as the vacancy title.
    position: Mapped[str] = mapped_column(String(200))
    salary: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    salary_period: Mapped[str] = mapped_column(String(8), default="month", server_default="month")
    start_date: Mapped[date | None] = mapped_column(Date)
    # "reply to all with your signed copy by" this date.
    reply_by: Mapped[date | None] = mapped_column(Date)
    # The numbered "Attached herewith" list, the guideline bullets and the password line, as HR edited them.
    documents: Mapped[list] = mapped_column(JSONType)
    guideline: Mapped[list] = mapped_column(JSONType)
    password_hint: Mapped[str] = mapped_column(String(200), default="", server_default="")
    # Addresses copied on the email (the candidate replies to all of them).
    cc: Mapped[list] = mapped_column(JSONType)
    decline_reason: Mapped[str | None] = mapped_column(Text)
    sent_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    responded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)


class OfferAttachment(SoftDeleteMixin, Base):
    """A file sent with the offer email (the offer letter, forms). Stored here so Gmail sending can attach it."""
    __tablename__ = "offer_attachments"
    __table_args__ = (CheckConstraint("size_bytes > 0", name="offer_attachment_size"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id", ondelete="RESTRICT"), index=True)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    file_bytes: Mapped[bytes] = mapped_column(LargeBinary)
