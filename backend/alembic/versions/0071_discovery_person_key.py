"""Potential-candidate matches can hold resumes staff uploaded to external vacancies, not only portal applicants.

A result names its person by key, as the Candidates page groups people: a portal applicant's account
("user:<id>"), else the email read off an uploaded resume ("email:<address>"), else that upload ("app:<id>").
candidate_id stays for accounts and is empty for uploaded resumes. Existing results all belong to accounts.

Revision ID: 0071_discovery_person_key
Revises: 0070_interview_question_snapshot
"""
import sqlalchemy as sa
from alembic import op

revision = "0071_discovery_person_key"
down_revision = "0070_interview_question_snapshot"
branch_labels = None
depends_on = None

TABLE = "candidate_discovery_results"

# The history guard from 0033, with the person key frozen alongside the account.
GUARD = """CREATE OR REPLACE FUNCTION wehire_guard_discovery() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Discovery history is retained' USING ERRCODE='23514'; END IF;
      IF NEW.snapshot IS DISTINCT FROM OLD.snapshot THEN RAISE EXCEPTION 'Discovery inputs are frozen' USING ERRCODE='23514'; END IF;
      IF TG_TABLE_NAME = 'candidate_discovery_runs' THEN
        IF (NEW.vacancy_id,NEW.configuration_id,NEW.requested_by_id,NEW.trigger,NEW.request_key)
          IS DISTINCT FROM (OLD.vacancy_id,OLD.configuration_id,OLD.requested_by_id,OLD.trigger,OLD.request_key)
        THEN RAISE EXCEPTION 'Discovery identity is frozen' USING ERRCODE='23514'; END IF;
      ELSE
        IF (NEW.run_id,NEW.candidate_id,{person}NEW.position) IS DISTINCT FROM (OLD.run_id,OLD.candidate_id,{old_person}OLD.position)
          OR OLD.status IN ('succeeded','failed','unavailable')
        THEN RAISE EXCEPTION 'Discovery evaluation is frozen' USING ERRCODE='23514'; END IF;
      END IF;
      RETURN NEW;
    END $$;"""


def upgrade():
    op.add_column(TABLE, sa.Column("person_key", sa.String(300)))
    # The history guard refuses any change to finished results, so it steps aside for this one-time fill.
    op.execute(f"ALTER TABLE {TABLE} DISABLE TRIGGER guard_discovery")
    op.execute(f"UPDATE {TABLE} SET person_key = 'user:' || CAST(candidate_id AS VARCHAR)")
    op.execute(f"ALTER TABLE {TABLE} ENABLE TRIGGER guard_discovery")
    op.alter_column(TABLE, "person_key", nullable=False)
    op.alter_column(TABLE, "candidate_id", nullable=True)
    op.drop_constraint("uq_candidate_discovery_results_run_id", TABLE, type_="unique")
    op.create_unique_constraint("uq_discovery_run_person", TABLE, ["run_id", "person_key"])
    op.create_check_constraint("discovery_person", TABLE,
        "(candidate_id IS NOT NULL AND person_key = 'user:' || CAST(candidate_id AS VARCHAR)) OR "
        "(candidate_id IS NULL AND (person_key LIKE 'email:%' OR person_key LIKE 'app:%'))")
    op.execute(GUARD.format(person="NEW.person_key,", old_person="OLD.person_key,"))


def downgrade():
    # Fails while matches of uploaded resumes exist (they have no account to fall back to).
    op.execute(GUARD.format(person="", old_person=""))
    op.drop_constraint("discovery_person", TABLE, type_="check")
    op.drop_constraint("uq_discovery_run_person", TABLE, type_="unique")
    op.create_unique_constraint("uq_candidate_discovery_results_run_id", TABLE, ["run_id", "candidate_id"])
    op.alter_column(TABLE, "candidate_id", nullable=False)
    op.drop_column(TABLE, "person_key")
