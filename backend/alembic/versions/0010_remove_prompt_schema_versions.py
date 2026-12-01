"""Remove prompt/schema tracking while preserving calls, evidence and parser history."""
from alembic import op

revision = "0010_remove_ai_versions"
down_revision = "0009_resume_evidence"
branch_labels = None
depends_on = None


def upgrade():
    # Keep all immutable-source, terminal-state and usage protections; only the
    # removed metadata fields disappear from the trigger's source tuple.
    op.execute("""CREATE OR REPLACE FUNCTION wehire_guard_llm_call() RETURNS trigger LANGUAGE plpgsql AS $$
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
        NEW.configuration_id,NEW.source_revision,NEW.provider,NEW.requested_model,NEW.started_at)
        IS DISTINCT FROM ROW(OLD.job_id,OLD.attempt,OLD.agent_name,OLD.call_number,OLD.call_purpose,OLD.parent_call_id,
        OLD.configuration_id,OLD.source_revision,OLD.provider,OLD.requested_model,OLD.started_at) THEN
        RAISE EXCEPTION 'LLM call source is immutable' USING ERRCODE='23514'; END IF;
      IF OLD.response_received_at IS NOT NULL AND ROW(NEW.provider_request_id,NEW.returned_model,NEW.input_tokens,
        NEW.output_tokens,NEW.total_tokens,NEW.response_received_at)
        IS DISTINCT FROM ROW(OLD.provider_request_id,OLD.returned_model,OLD.input_tokens,
        OLD.output_tokens,OLD.total_tokens,OLD.response_received_at) THEN
        RAISE EXCEPTION 'Reported LLM usage is immutable' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;""")
    for table in ("llm_calls", "evidence_extractions"):
        op.drop_column(table, "prompt_version")
        op.drop_column(table, "schema_version")


def downgrade():
    raise RuntimeError("Removed diagnostic metadata cannot be reconstructed; use a reviewed forward migration")
