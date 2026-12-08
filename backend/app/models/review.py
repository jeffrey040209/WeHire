"""Append-only recommendations and separately confirmed human decisions."""
from sqlalchemy import ForeignKey,Identity,Integer,JSON,String,Text,UniqueConstraint,event,inspect,CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,mapped_column,Session
from app.db.base import Base,SoftDeleteMixin

class ScreeningRecommendation(SoftDeleteMixin,Base):
    __tablename__='screening_recommendations'
    __table_args__=(CheckConstraint("category IN ('priority_review','standard_review','lower_match','requirement_check','processing_issue')",name='recommendation_category'),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    job_id:Mapped[int]=mapped_column(ForeignKey('processing_jobs.id',ondelete='RESTRICT'),unique=True)
    application_id:Mapped[int]=mapped_column(ForeignKey('applications.id',ondelete='RESTRICT'),index=True)
    screening_result_id:Mapped[int]=mapped_column(ForeignKey('screening_results.id',ondelete='RESTRICT'))
    eligibility_submission_id:Mapped[int|None]=mapped_column(ForeignKey('eligibility_submissions.id',ondelete='RESTRICT'))
    category:Mapped[str]=mapped_column(String(32))
    data:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,'postgresql'))

class ScreeningDecision(SoftDeleteMixin,Base):
    __tablename__='screening_decisions'
    __table_args__=(UniqueConstraint('application_id','idempotency_key',name='uq_review_decision_key'),CheckConstraint("outcome IN ('shortlist','hold','reject')",name='decision_outcome'),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    application_id:Mapped[int]=mapped_column(ForeignKey('applications.id',ondelete='RESTRICT'),index=True)
    recommendation_id:Mapped[int|None]=mapped_column(ForeignKey('screening_recommendations.id',ondelete='RESTRICT'))
    actor_id:Mapped[int]=mapped_column(ForeignKey('users.id',ondelete='RESTRICT'))
    outcome:Mapped[str]=mapped_column(String(16))
    remark:Mapped[str|None]=mapped_column(Text,nullable=True)
    idempotency_key:Mapped[str]=mapped_column(String(128))
    request_data:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,'postgresql'))
    
class ScreeningValidation(SoftDeleteMixin,Base):
    """Append-only quality validation of one recommendation (deterministic checks + model review)."""
    __tablename__='screening_validations'
    __table_args__=(CheckConstraint("verdict IN ('passed','warnings','manual_review')",name='validation_verdict'),
        CheckConstraint("rerun_target IS NULL OR rerun_target IN ('matching','recommendation')",name='validation_rerun_target'),
        CheckConstraint("round IN (0,1)",name='validation_round'),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    job_id:Mapped[int]=mapped_column(ForeignKey('processing_jobs.id',ondelete='RESTRICT'),unique=True)
    application_id:Mapped[int]=mapped_column(ForeignKey('applications.id',ondelete='RESTRICT'),index=True)
    recommendation_id:Mapped[int]=mapped_column(ForeignKey('screening_recommendations.id',ondelete='RESTRICT'),index=True)
    round:Mapped[int]=mapped_column(Integer)
    verdict:Mapped[str]=mapped_column(String(16))
    rerun_target:Mapped[str|None]=mapped_column(String(16),nullable=True)
    data:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,'postgresql'))

@event.listens_for(Session,'before_flush')
def immutable_review(db,*_):
    for row in list(db.dirty)+list(db.deleted):
        if isinstance(row,(ScreeningRecommendation,ScreeningDecision,ScreeningValidation)) and inspect(row).persistent and (row in db.deleted or db.is_modified(row)):
            raise ValueError('Review history is immutable')
