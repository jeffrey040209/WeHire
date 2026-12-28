"""Per-staff read markers and choices for in-app notifications."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Identity, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin


class StaffNotificationState(SoftDeleteMixin, Base):
    __tablename__ = "staff_notification_states"
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True)
    # Applications up to this ID have been seen; IDs only grow, so newer ones count as new.
    applications_seen_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Notification kinds this person turned off in Settings ("application", "interview", "feedback", "decision").
    muted: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"), default=list, server_default="[]")
    # Interview, feedback and decision notifications up to this time have been seen (applications use the ID above).
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
