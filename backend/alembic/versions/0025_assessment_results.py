"""External DISC/IQ screenshots, reported fields and independent explanations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision='0025_assessment_results'
down_revision='0024_salary_research'
branch_labels=None
depends_on=None

def identifier():return sa.Column('id',sa.Integer(),sa.Identity(start=1),primary_key=True)
def fk(name,table,**kwargs):return sa.Column(name,sa.Integer(),sa.ForeignKey(table+'.id',ondelete='RESTRICT'),nullable=False,**kwargs)
def times():return [sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),sa.Column('deleted_at',sa.DateTime(timezone=True))]

def upgrade():
    op.create_table('assessment_submissions',identifier(),fk('application_id','applications'),fk('configuration_id','vacancy_configurations'),sa.Column('kind',sa.String(8),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('provider',sa.String(32),nullable=False),fk('uploaded_by','users'),sa.Column('idempotency_key',sa.String(128),nullable=False),*times(),sa.UniqueConstraint('application_id','kind','version',name='uq_assessment_version'),sa.UniqueConstraint('application_id','idempotency_key',name='uq_assessment_request'),sa.CheckConstraint("kind IN ('disc','iq')",name='assessment_kind'),sa.CheckConstraint('version > 0',name='assessment_version'))
    op.create_index('ix_assessment_submissions_application_id','assessment_submissions',['application_id'])
    op.create_table('assessment_images',identifier(),fk('submission_id','assessment_submissions'),sa.Column('position',sa.Integer(),nullable=False),sa.Column('original_filename',sa.String(255),nullable=False),sa.Column('media_type',sa.String(40),nullable=False),sa.Column('size_bytes',sa.Integer(),nullable=False),sa.Column('width',sa.Integer(),nullable=False),sa.Column('height',sa.Integer(),nullable=False),*times(),sa.UniqueConstraint('submission_id','position',name='uq_assessment_image_position'),sa.CheckConstraint('position BETWEEN 1 AND 3',name='assessment_image_position'))
    op.create_index('ix_assessment_images_submission_id','assessment_images',['submission_id'])
    op.create_table('assessment_image_contents',identifier(),fk('image_id','assessment_images',unique=True),sa.Column('file_bytes',sa.LargeBinary(),nullable=False),*times())
    op.create_table('assessment_extractions',identifier(),fk('job_id','processing_jobs',unique=True),fk('submission_id','assessment_submissions'),sa.Column('data',postgresql.JSONB(),nullable=False),*times())
    op.create_index('ix_assessment_extractions_submission_id','assessment_extractions',['submission_id'])
    op.create_table('assessment_interpretations',identifier(),fk('extraction_id','assessment_extractions',unique=True),fk('job_id','processing_jobs',unique=True),sa.Column('data',postgresql.JSONB(),nullable=False),*times())
    for table in ('assessment_submissions','assessment_images','assessment_image_contents','assessment_extractions','assessment_interpretations'):
        op.create_index('ix_'+table+'_deleted_at',table,['deleted_at'])
        op.execute(f'CREATE TRIGGER guard_{table} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()')

def downgrade():raise RuntimeError('Assessment history is retained; use a forward migration')
