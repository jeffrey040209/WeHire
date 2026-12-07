"""Salary research, immutable staff reviews and independent external-tool accounting."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision="0024_salary_research"
down_revision="0023_vacancy_cgpa_experience"
branch_labels=None
depends_on=None

def timestamps():
    return [sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('deleted_at',sa.DateTime(timezone=True))]
def identifier():return sa.Column('id',sa.Integer(),sa.Identity(start=1),primary_key=True)
def fk(name,table,**kwargs):return sa.Column(name,sa.Integer(),sa.ForeignKey(table+'.id',ondelete='RESTRICT'),nullable=False,**kwargs)

def upgrade():
    op.create_table('research_tool_budgets',identifier(),sa.Column('month',sa.String(7),nullable=False,unique=True),
        sa.Column('reserved',sa.Integer(),nullable=False),*timestamps(),sa.CheckConstraint('reserved >= 0',name='research_budget_nonnegative'))
    op.create_table('research_tool_calls',identifier(),fk('job_id','processing_jobs'),
        sa.Column('attempt',sa.Integer(),nullable=False),sa.Column('search_number',sa.Integer(),nullable=False),
        sa.Column('tool',sa.String(40),nullable=False),sa.Column('query',sa.String(1000),nullable=False),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('error_code',sa.String(50)),
        sa.Column('provider_request_id',sa.String(200)),sa.Column('reported_credits',sa.Integer()),sa.Column('data',postgresql.JSONB()),
        *timestamps(),sa.UniqueConstraint('job_id','attempt','search_number',name='uq_research_tool_call'))
    op.create_index('ix_research_tool_calls_job_id','research_tool_calls',['job_id'])
    op.create_table('salary_research',identifier(),fk('job_id','processing_jobs',unique=True),fk('configuration_id','vacancy_configurations'),
        sa.Column('data',postgresql.JSONB(),nullable=False),*timestamps())
    op.create_index('ix_salary_research_configuration_id','salary_research',['configuration_id'])
    op.create_table('salary_reviews',identifier(),fk('research_id','salary_research'),fk('actor_id','users'),
        sa.Column('action',sa.String(16),nullable=False),sa.Column('reason',sa.String(2000),nullable=False),
        sa.Column('data',postgresql.JSONB(),nullable=False),*timestamps(),
        sa.UniqueConstraint('research_id','action',name='uq_salary_review_action'),
        sa.CheckConstraint("action IN ('approve','dismiss','apply')",name='salary_review_action'))
    op.create_index('ix_salary_reviews_research_id','salary_reviews',['research_id'])
    for table in ('research_tool_budgets','research_tool_calls','salary_research','salary_reviews'):
        op.create_index('ix_'+table+'_deleted_at',table,['deleted_at'])
    for table in ('salary_research','salary_reviews'):
        op.execute(f'CREATE TRIGGER guard_{table} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()')

def downgrade():
    raise RuntimeError('Preserve research and review history; use a forward migration')
