"""Private recruitment graph runs and transactional checkpoints; no historical jobs dispatched."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision='0015_recruitment_pipeline'
down_revision='0014_resume_matching'
branch_labels=None
depends_on=None

def upgrade():
    def stamps():return [sa.Column('created_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column('deleted_at',sa.DateTime(timezone=True))]
    op.create_table('recruitment_runs',sa.Column('id',sa.Integer(),sa.Identity(start=1),primary_key=True),
        sa.Column('scope_key',sa.String(128),nullable=False),sa.Column('kind',sa.String(16),nullable=False),
        sa.Column('vacancy_id',sa.Integer(),sa.ForeignKey('vacancies.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('configuration_id',sa.Integer(),sa.ForeignKey('vacancy_configurations.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('document_id',sa.Integer(),sa.ForeignKey('documents.id',ondelete='RESTRICT')),
        sa.Column('application_id',sa.Integer(),sa.ForeignKey('applications.id',ondelete='RESTRICT')),
        sa.Column('actor_id',sa.Integer(),sa.ForeignKey('users.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('stage_job_id',sa.Integer(),sa.ForeignKey('processing_jobs.id',ondelete='RESTRICT')),
        sa.Column('status',sa.String(40),nullable=False),sa.Column('state',postgresql.JSONB(),nullable=False),*stamps(),sa.UniqueConstraint('scope_key',name='uq_recruitment_scope'))
    op.create_table('recruitment_checkpoints',sa.Column('id',sa.Integer(),sa.Identity(start=1),primary_key=True),
        sa.Column('run_id',sa.Integer(),sa.ForeignKey('recruitment_runs.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('checkpoint_id',sa.String(100),nullable=False),sa.Column('parent_id',sa.String(100)),
        sa.Column('data',postgresql.JSONB(),nullable=False),*stamps(),sa.UniqueConstraint('run_id','checkpoint_id',name='uq_recruitment_checkpoint'))
    for table,fields in [('recruitment_runs',['vacancy_id','stage_job_id','deleted_at']),('recruitment_checkpoints',['run_id','deleted_at'])]:
        for field in fields:op.create_index('ix_'+table+'_'+field,table,[field])

def downgrade():raise RuntimeError('Preserve workflow history; use a reviewed forward migration')
