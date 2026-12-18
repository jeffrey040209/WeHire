"""Per-staff read marker for in-app notifications (new candidate applications)."""
from sqlalchemy import ForeignKey, Identity, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin


class StaffNotificationState(SoftDeleteMixin, Base):
    __tablename__ = "staff_notification_states"
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True)
    # Applications up to this ID have been seen; IDs only grow, so newer ones count as new.
    applications_seen_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
