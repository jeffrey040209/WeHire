"""Persistence for vacancy context selections; services own permissions and transactions."""
from sqlalchemy import func, select

from app.core.security import now
from app.models.vacancy_context import VacancyContextDocument


def active(db, configuration_id):
    return list(db.scalars(select(VacancyContextDocument)
        .where(VacancyContextDocument.configuration_id == configuration_id)
        .order_by(VacancyContextDocument.id)))


def active_for_document(db, configuration_id, document_id):
    return db.scalar(select(VacancyContextDocument).where(
        VacancyContextDocument.configuration_id == configuration_id,
        VacancyContextDocument.document_id == document_id))


def count(db, configuration_id):
    return db.scalar(select(func.count()).select_from(VacancyContextDocument)
        .where(VacancyContextDocument.configuration_id == configuration_id))


def selection(db, configuration_id, selection_id, *, include_removed=False):
    statement = select(VacancyContextDocument).where(
        VacancyContextDocument.id == selection_id,
        VacancyContextDocument.configuration_id == configuration_id)
    if include_removed:
        statement = statement.execution_options(include_deleted=True)
    return db.scalar(statement)


def create(db, **values):
    row = VacancyContextDocument(**values)
    db.add(row)
    db.flush()
    return row


def remove(row, actor_id):
    """Soft-delete the selection only; the referenced library document is not touched."""
    row.removed_by = actor_id
    row.deleted_at = now()
