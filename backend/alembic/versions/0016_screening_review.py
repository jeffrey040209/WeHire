"""Private recommendation proposals and append-only staff decisions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision='0016_screening_review'
down_revision='0015_recruitment_pipeline'
branch_labels=None
depends_on=None

def upgrade():
    def pk():return sa.Column('id',sa.Integer(),sa.Identity(start=1),primary_key=True)
    def fk(name,table,nullable=False):return sa.Column(name,sa.Integer(),sa.ForeignKey(table+'.id',ondelete='RESTRICT'),nullable=nullable)
    def stamps():return [sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column('deleted_at',sa.DateTime(timezone=True))]
    op.create_table('screening_recommendations',pk(),sa.Column('job_id',sa.Integer(),sa.ForeignKey('processing_jobs.id',ondelete='RESTRICT'),unique=True,nullable=False),fk('application_id','applications'),fk('screening_result_id','screening_results'),fk('eligibility_submission_id','eligibility_submissions',True),sa.Column('category',sa.String(32),nullable=False),sa.Column('data',postgresql.JSONB(),nullable=False),*stamps(),sa.CheckConstraint("category IN ('priority_review','standard_review','lower_match','requirement_check','processing_issue')",name='recommendation_category'))
    op.create_table('screening_decisions',pk(),fk('application_id','applications'),fk('recommendation_id','screening_recommendations',True),fk('actor_id','users'),sa.Column('outcome',sa.String(16),nullable=False),sa.Column('reason',sa.Text(),nullable=False),sa.Column('idempotency_key',sa.String(128),nullable=False),sa.Column('request_data',postgresql.JSONB(),nullable=False),*stamps(),sa.UniqueConstraint('application_id','idempotency_key',name='uq_review_decision_key'),sa.CheckConstraint("outcome IN ('shortlist','hold','reject')",name='decision_outcome'),sa.CheckConstraint("length(trim(reason))>0",name='decision_reason'))
    for table in ['screening_recommendations','screening_decisions']:
        for field in ['application_id','deleted_at']:op.create_index('ix_'+table+'_'+field,table,[field])
        op.execute(f'CREATE TRIGGER guard_{table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()')

def downgrade():raise RuntimeError('Preserve recommendation/decision history; use a reviewed forward migration')
