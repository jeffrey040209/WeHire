"""Discovery is provisional: these rows never create applications or screening results."""
from sqlalchemy import CheckConstraint, ForeignKey, Identity, Index, Integer, JSON, String, UniqueConstraint, text, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column
from app.db.base import Base, SoftDeleteMixin


class CandidateDiscoveryRun(SoftDeleteMixin, Base):
    __tablename__ = "candidate_discovery_runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','running','ready','failed')", name="discovery_run_status"),
        CheckConstraint("trigger IN ('approval','refresh')", name="discovery_trigger"),
        UniqueConstraint("requested_by_id", "configuration_id", "request_key"),
        Index("uq_discovery_active_configuration", "configuration_id", unique=True,
            postgresql_where=text("status IN ('queued','running') AND deleted_at IS NULL"),
            sqlite_where=text("status IN ('queued','running') AND deleted_at IS NULL")),
        Index("uq_discovery_approval_configuration", "configuration_id", unique=True,
            postgresql_where=text("trigger = 'approval'"), sqlite_where=text("trigger = 'approval'")),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), index=True)
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))
    request_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    phase: Mapped[str] = mapped_column(String(24))
    snapshot: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    retrieval_job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"))
    failure_code: Mapped[str | None] = mapped_column(String(40))


class CandidateDiscoveryResult(SoftDeleteMixin, Base):
    __tablename__ = "candidate_discovery_results"
    __table_args__ = (UniqueConstraint("run_id", "person_key", name="uq_discovery_run_person"),
        # An account's key is its id; an uploaded resume (no account) is keyed by its email or upload.
        CheckConstraint("(candidate_id IS NOT NULL AND person_key = 'user:' || CAST(candidate_id AS VARCHAR)) OR "
                        "(candidate_id IS NULL AND (person_key LIKE 'email:%' OR person_key LIKE 'app:%'))", name="discovery_person"),
        UniqueConstraint("run_id", "position", name="uq_discovery_run_position"),
        # Retain the original SQL bound for historical ten-person runs; current dispatch is capped at five.
        CheckConstraint("position >= 0 AND position < 10", name="discovery_position"),
        CheckConstraint("status IN ('pending','succeeded','failed','unavailable')", name="discovery_result_status"),
        CheckConstraint("category IS NULL OR category IN ('strong_potential','potential_fit','limited_fit')", name="discovery_category"),
        CheckConstraint("(status = 'succeeded' AND category IS NOT NULL) OR (status <> 'succeeded' AND category IS NULL)", name="discovery_outcome"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("candidate_discovery_runs.id", ondelete="RESTRICT"), index=True)
    # The portal applicant's account; None for a resume uploaded to an external vacancy (see person_key).
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    person_key: Mapped[str] = mapped_column(String(300))
    position: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    category: Mapped[str | None] = mapped_column(String(24))
    data: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    failure_code: Mapped[str | None] = mapped_column(String(40))


@event.listens_for(Session, "before_flush")
def preserve_discovery_inputs(db, *_):
    for row in list(db.dirty) + list(db.deleted):
        if isinstance(row, (CandidateDiscoveryRun, CandidateDiscoveryResult)) and inspect(row).persistent:
            fields = ("snapshot", "configuration_id", "requested_by_id", "vacancy_id", "trigger", "request_key") if isinstance(row, CandidateDiscoveryRun) else ("snapshot", "run_id", "candidate_id", "person_key", "position")
            if row in db.deleted or any(inspect(row).attrs[key].history.has_changes() for key in fields):
                raise ValueError("Frozen discovery inputs cannot be changed")
            if isinstance(row, CandidateDiscoveryResult):
                previous = inspect(row).attrs.status.history.deleted
                if (previous[0] if previous else row.status) in {"succeeded", "failed", "unavailable"} and db.is_modified(row):
                    raise ValueError("Terminal discovery evaluations are immutable")
