"""Retained LLM request outcomes and provider-reported usage, one row per call."""
from alembic import op
import sqlalchemy as sa

revision="0007_llm_calls"
down_revision="0006_ai_scorecards"
branch_labels=None
depends_on=None


def upgrade():
    def fk(name,table,nullable=False):
        return sa.Column(name,sa.Integer(),sa.ForeignKey(table+".id",ondelete="RESTRICT"),nullable=nullable)
    token_fields=("input_tokens","output_tokens","total_tokens")
    op.create_table("llm_calls",
        sa.Column("id",sa.Integer(),sa.Identity(start=1),primary_key=True),fk("job_id","processing_jobs"),
        sa.Column("attempt",sa.Integer(),nullable=False),sa.Column("agent_name",sa.String(100),nullable=False),
        sa.Column("call_number",sa.Integer(),nullable=False),sa.Column("call_purpose",sa.String(32),nullable=False),
        fk("parent_call_id","llm_calls",True),fk("configuration_id","vacancy_configurations"),
        sa.Column("source_revision",sa.Integer(),nullable=False),sa.Column("provider",sa.String(32),nullable=False),
        sa.Column("requested_model",sa.String(100),nullable=False),sa.Column("returned_model",sa.String(200)),
        sa.Column("provider_request_id",sa.String(200)),sa.Column("prompt_version",sa.String(64),nullable=False),
        sa.Column("schema_version",sa.String(64),nullable=False),
        sa.Column("status",sa.String(16),nullable=False,server_default="started"),
        sa.Column("validation_status",sa.String(16),nullable=False,server_default="pending"),
        sa.Column("error_code",sa.String(40)),sa.Column("duration_ms",sa.BigInteger()),
        *[sa.Column(c,sa.BigInteger()) for c in token_fields],
        sa.Column("started_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("response_received_at",sa.DateTime(timezone=True)),sa.Column("completed_at",sa.DateTime(timezone=True)),
        sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("deleted_at",sa.DateTime(timezone=True)),
        sa.UniqueConstraint("job_id","attempt","agent_name","call_number",name="uq_llm_call_identity"),
        sa.CheckConstraint("attempt > 0 AND call_number > 0 AND source_revision > 0",name="llm_call_numbers"),
        sa.CheckConstraint("status IN ('started','received','completed','failed','interrupted')",name="llm_call_status"),
        sa.CheckConstraint("validation_status IN ('pending','passed','failed','not_run')",name="llm_validation_status"),
        sa.CheckConstraint("duration_ms IS NULL OR duration_ms >= 0",name="llm_duration"),
        *[sa.CheckConstraint(f"{c} IS NULL OR {c} >= 0",name=f"llm_{c}") for c in token_fields])
    op.create_index("ix_llm_calls_job_id","llm_calls",["job_id"])
    op.create_index("ix_llm_calls_deleted_at","llm_calls",["deleted_at"])
    op.execute("""CREATE FUNCTION wehire_guard_llm_call() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'LLM accounting cannot be deleted' USING ERRCODE='23514'; END IF;
      IF NEW.deleted_at IS NOT NULL THEN RAISE EXCEPTION 'LLM accounting cannot be archived' USING ERRCODE='23514'; END IF;
      IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'started' OR NEW.validation_status <> 'pending' THEN
          RAISE EXCEPTION 'LLM calls must start pending' USING ERRCODE='23514'; END IF;
        RETURN NEW;
      END IF;
      IF OLD.status IN ('completed','failed') AND to_jsonb(NEW) IS DISTINCT FROM to_jsonb(OLD) THEN
        RAISE EXCEPTION 'Terminal LLM accounting is immutable' USING ERRCODE='23514'; END IF;
      IF ROW(NEW.job_id,NEW.attempt,NEW.agent_name,NEW.call_number,NEW.call_purpose,NEW.parent_call_id,
        NEW.configuration_id,NEW.source_revision,NEW.provider,NEW.requested_model,NEW.prompt_version,NEW.schema_version,NEW.started_at)
        IS DISTINCT FROM ROW(OLD.job_id,OLD.attempt,OLD.agent_name,OLD.call_number,OLD.call_purpose,OLD.parent_call_id,
        OLD.configuration_id,OLD.source_revision,OLD.provider,OLD.requested_model,OLD.prompt_version,OLD.schema_version,OLD.started_at) THEN
        RAISE EXCEPTION 'LLM call source is immutable' USING ERRCODE='23514'; END IF;
      IF OLD.response_received_at IS NOT NULL AND ROW(NEW.provider_request_id,NEW.returned_model,NEW.input_tokens,
        NEW.output_tokens,NEW.total_tokens,NEW.response_received_at)
        IS DISTINCT FROM ROW(OLD.provider_request_id,OLD.returned_model,OLD.input_tokens,
        OLD.output_tokens,OLD.total_tokens,OLD.response_received_at) THEN
        RAISE EXCEPTION 'Reported LLM usage is immutable' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;""")
    op.execute("CREATE TRIGGER guard_llm_call BEFORE INSERT OR UPDATE OR DELETE ON llm_calls FOR EACH ROW EXECUTE FUNCTION wehire_guard_llm_call()")


def downgrade():
    raise RuntimeError("Use a reviewed forward migration; retain LLM accounting history.")
