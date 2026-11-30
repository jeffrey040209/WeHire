"""Append-only receipt linking a reviewed proposal to its applied draft revision."""
from sqlalchemy import ForeignKey, Identity, Integer, UniqueConstraint, event, inspect
from sqlalchemy.orm import Mapped, Session, mapped_column
from app.db.base import Base, SoftDeleteMixin


class ScorecardApplication(SoftDeleteMixin, Base):
    __tablename__ = "scorecard_applications"
    __table_args__ = (UniqueConstraint("configuration_id", "applied_revision", name="uq_scorecard_applied_revision"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    applied_revision: Mapped[int] = mapped_column(Integer)
    applied_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


@event.listens_for(Session, "before_flush")
def immutable_receipts(db, *_):
    for item in list(db.dirty) + list(db.deleted):
        if isinstance(item, ScorecardApplication) and inspect(item).persistent and (item in db.deleted or db.is_modified(item)):
            raise ValueError("Scorecard application receipts are append-only")
