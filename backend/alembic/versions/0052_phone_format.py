"""Store Malaysian contact numbers in one format: 01100000000 becomes +60 11-0000 0000.

Covers candidate accounts and numbers read from external resumes. The formatter is copied here on
purpose so this revision never changes when the application code does. Downgrade keeps the formatted
values, since the original spelling is not kept.
"""
import re

from alembic import op
import sqlalchemy as sa

revision = "0052_phone_format"
down_revision = "0051_external_contact"
branch_labels = None
depends_on = None


def _malaysian(n):
    if n.startswith(("1300", "1800")):
        return None
    if n[:1] == "1" and len(n) in (9, 10):
        return f"{n[:2]}-{n[2:-4]} {n[-4:]}"
    if n[:1] == "3" and len(n) == 9:
        return f"3-{n[1:5]} {n[5:]}"
    if n[:1] in "45679" and len(n) == 8:
        return f"{n[0]}-{n[1:4]} {n[4:]}"
    if n[:1] == "8" and len(n) == 8:
        return f"{n[:2]}-{n[2:5]} {n[5:]}"
    return None


def _format(value):
    plus = value.lstrip("( ").startswith("+")
    digits = re.sub(r"\D", "", value)
    national = None
    if digits.startswith("60") and (plus or len(digits) in (10, 11, 12)):
        national = digits[2:]
    elif digits.startswith("0"):  # no country code starts with 0, so "+011..." is a local number
        national = digits[1:]
    grouped = _malaysian(national) if national else None
    return f"+60 {grouped}" if grouped else value


def upgrade():
    bind = op.get_bind()
    for table, column in (("users", "phone"), ("applications", "external_phone")):
        rows = bind.execute(sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()
        for row_id, value in rows:
            formatted = _format(value)
            if formatted != value:
                bind.execute(sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :i"), {"v": formatted, "i": row_id})


def downgrade():
    pass
