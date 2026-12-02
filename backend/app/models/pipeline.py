"""Private orchestration identities and transactional LangGraph checkpoints."""
from sqlalchemy import ForeignKey, Identity, Integer, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin

class RecruitmentRun(SoftDeleteMixin,Base):
    __tablename__="recruitment_runs"
    __table_args__=(UniqueConstraint("scope_key",name="uq_recruitment_scope"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    scope_key:Mapped[str]=mapped_column(String(128))
    kind:Mapped[str]=mapped_column(String(16))
    vacancy_id:Mapped[int]=mapped_column(ForeignKey("vacancies.id",ondelete="RESTRICT"),index=True)
    configuration_id:Mapped[int]=mapped_column(ForeignKey("vacancy_configurations.id",ondelete="RESTRICT"))
    document_id:Mapped[int|None]=mapped_column(ForeignKey("documents.id",ondelete="RESTRICT"))
    application_id:Mapped[int|None]=mapped_column(ForeignKey("applications.id",ondelete="RESTRICT"))
    actor_id:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    stage_job_id:Mapped[int|None]=mapped_column(ForeignKey("processing_jobs.id",ondelete="RESTRICT"),index=True)
    status:Mapped[str]=mapped_column(String(40),default="pending")
    state:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,"postgresql"),default=dict)

class GraphCheckpoint(SoftDeleteMixin,Base):
    __tablename__="recruitment_checkpoints"
    __table_args__=(UniqueConstraint("run_id","checkpoint_id",name="uq_recruitment_checkpoint"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    run_id:Mapped[int]=mapped_column(ForeignKey("recruitment_runs.id",ondelete="RESTRICT"),index=True)
    checkpoint_id:Mapped[str]=mapped_column(String(100))
    parent_id:Mapped[str|None]=mapped_column(String(100))
    data:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,"postgresql"))
