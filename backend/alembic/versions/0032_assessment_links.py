"""Administrator-managed DISC/IQ test links, seeded with the links previously hard-coded in the frontend."""
from alembic import op
import sqlalchemy as sa

revision = "0032_assessment_links"
down_revision = "0031_candidate_evidence_index"
branch_labels = None
depends_on = None

SEED = [
    ("disc", "123test", "https://www.123test.com/disc-personality-test/"),
    ("disc", "Crystal", "https://www.crystalknows.com/free-disc-assessment"),
    ("disc", "Truity", "https://www.truity.com/test/disc-personality-test"),
    ("iq", "Mensa IQ Challenge", "https://www.mensa.org/mensa-iq-challenge/#test"),
]


def upgrade():
    table = op.create_table("assessment_links",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind IN ('disc', 'iq')", name="assessment_link_kind"),
        sa.CheckConstraint("url LIKE 'https://%'", name="assessment_link_https"))
    op.create_index("ix_assessment_links_deleted_at", "assessment_links", ["deleted_at"])
    op.bulk_insert(table, [{"kind": kind, "name": name, "url": url} for kind, name, url in SEED])


def downgrade():
    op.drop_index("ix_assessment_links_deleted_at", table_name="assessment_links")
    op.drop_table("assessment_links")
