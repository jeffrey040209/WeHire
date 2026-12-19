"""Email and contact number for external applications, read from the resume text.

Backfills applications already screened from their stored resume text. The pattern logic is copied
here on purpose so this revision never changes when the application code does.
"""
import re

from alembic import op
import sqlalchemy as sa

revision = "0051_external_contact"
down_revision = "0050_user_profile"
branch_labels = None
depends_on = None

_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}(?![\w-])")
_PHONE = re.compile(r"(?<![\w+])(\+?\(?\d[\d\s().\-]{6,22}\d)(?!\w)")
_IC = re.compile(r"^\d{6}-\d{2}-\d{4}$")
_YEARS = re.compile(r"^(19|20)\d{2}\D+(19|20)\d{2}$")
_VALID = re.compile(r"\+?[0-9(][0-9 ()\-]*")


def _contacts(text):
    email = _EMAIL.search(text)
    phone = None
    for match in _PHONE.finditer(text):
        value = re.sub(r"\s+", " ", match.group(1).replace(".", " ")).strip()
        digits = re.sub(r"\D", "", value)
        if 9 <= len(digits) <= 15 and not _IC.match(value) and not _YEARS.match(value) and _VALID.fullmatch(value):
            phone = value[:32]
            break
    return (email.group(0).lower()[:254] if email else None), phone


def upgrade():
    op.add_column("applications", sa.Column("external_email", sa.String(254), nullable=True))
    op.add_column("applications", sa.Column("external_phone", sa.String(32), nullable=True))
    bind = op.get_bind()
    rows = bind.execute(sa.text("""
        SELECT a.id, (
            SELECT e.id FROM documents d JOIN evidence_extractions e ON e.document_id = d.id
            WHERE d.application_id = a.id AND e.deleted_at IS NULL
            ORDER BY d.version DESC, e.id DESC LIMIT 1) AS extraction_id
        FROM applications a
        WHERE a.candidate_user_id IS NULL AND a.external_name IS NOT NULL""")).all()
    for application_id, extraction_id in rows:
        if extraction_id is None:
            continue
        texts = bind.execute(sa.text("SELECT text FROM evidence_sources WHERE extraction_id = :e ORDER BY segment_key"),
                             {"e": extraction_id}).scalars().all()
        email, phone = _contacts("\n".join(texts))
        if email or phone:
            bind.execute(sa.text("UPDATE applications SET external_email = :m, external_phone = :p WHERE id = :i"),
                         {"m": email, "p": phone, "i": application_id})


def downgrade():
    op.drop_column("applications", "external_phone")
    op.drop_column("applications", "external_email")
