"""Role-based vacancy access: HR sees every vacancy, a hiring manager only the vacancies they created.

Adds vacancies.created_by_id (backfilled from the vacancy.created audit event, else the earliest assignment),
removes hiring-manager access to vacancies they did not create, and gives every HR account access to every
live vacancy. Access checks keep reading vacancy_assignments, so no scope query changes.
"""
from alembic import op
import sqlalchemy as sa

revision = "0049_hr_vacancy_access"
down_revision = "0048_document_photos"
branch_labels = None
depends_on = None

ACTIVE_HR = """
    SELECT ur.user_id FROM user_roles ur JOIN roles r ON r.id = ur.role_id JOIN users u ON u.id = ur.user_id
    WHERE r.name = 'hr' AND ur.deleted_at IS NULL AND r.deleted_at IS NULL AND u.deleted_at IS NULL
"""


def upgrade():
    op.add_column("vacancies", sa.Column("created_by_id", sa.Integer(),
        sa.ForeignKey("users.id", name="fk_vacancies_created_by_id_users", ondelete="RESTRICT")))
    op.create_index("ix_vacancies_created_by_id", "vacancies", ["created_by_id"])

    op.execute("""
        UPDATE vacancies v SET created_by_id = COALESCE(
            (SELECT e.actor_user_id FROM audit_events e
              WHERE e.vacancy_id = v.id AND e.action = 'vacancy.created' AND e.actor_user_id IS NOT NULL
              ORDER BY e.id LIMIT 1),
            (SELECT a.user_id FROM vacancy_assignments a WHERE a.vacancy_id = v.id ORDER BY a.id LIMIT 1))
    """)

    # Hiring managers keep only the vacancies they created (HR accounts are handled below).
    op.execute(f"""
        UPDATE vacancy_assignments a SET deleted_at = now(), updated_at = now()
          FROM vacancies v
         WHERE v.id = a.vacancy_id AND a.deleted_at IS NULL
           AND a.user_id IS DISTINCT FROM v.created_by_id
           AND a.user_id NOT IN ({ACTIVE_HR})
    """)

    # Every HR account gets every live vacancy; a previously removed assignment is restored.
    op.execute(f"""
        INSERT INTO vacancy_assignments (user_id, vacancy_id)
        SELECT hr.user_id, v.id FROM ({ACTIVE_HR}) hr CROSS JOIN vacancies v WHERE v.deleted_at IS NULL
        ON CONFLICT (user_id, vacancy_id) DO UPDATE SET deleted_at = NULL, updated_at = now()
         WHERE vacancy_assignments.deleted_at IS NOT NULL
    """)


def downgrade():
    # Assignment changes are data, not schema: they are not reverted.
    op.drop_index("ix_vacancies_created_by_id", table_name="vacancies")
    op.drop_column("vacancies", "created_by_id")
