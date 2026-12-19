"""Vacancy access follows roles: HR is assigned to every vacancy, a hiring manager only to the vacancies they created.

Every staff scope check reads vacancy_assignments, so these helpers keep those rows in step with roles instead of
each check knowing about roles. Callers own the transaction.
"""
from sqlalchemy import or_, select

from app.db.soft_delete import soft_delete
from app.models import Role, User, UserRole, Vacancy, VacancyAssignment


def hr_user_ids(db):
    return set(db.scalars(select(User.id).join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id).where(Role.name == "hr")))


def _ensure(db, user_id, vacancy_id, existing=None):
    row = existing if existing is not None else db.scalar(select(VacancyAssignment).where(
        VacancyAssignment.user_id == user_id, VacancyAssignment.vacancy_id == vacancy_id,
    ).execution_options(include_deleted=True))
    if row is None:
        db.add(VacancyAssignment(user_id=user_id, vacancy_id=vacancy_id))
    elif row.deleted_at is not None:
        row.deleted_at = None


def vacancy_created(db, vacancy, creator_id):
    """The creator and every HR account get access to a new vacancy."""
    vacancy.created_by_id = creator_id
    for user_id in {creator_id, *hr_user_ids(db)}:
        _ensure(db, user_id, vacancy.id)
    db.flush()


def grant_hr(db, user_id):
    """A new HR account gets access to every live vacancy."""
    existing = {row.vacancy_id: row for row in db.scalars(select(VacancyAssignment).where(
        VacancyAssignment.user_id == user_id).execution_options(include_deleted=True))}
    for vacancy_id in db.scalars(select(Vacancy.id)):
        _ensure(db, user_id, vacancy_id, existing.get(vacancy_id) or None)
    db.flush()


def revoke_hr(db, user_id):
    """Losing HR leaves access only to the vacancies the user created."""
    rows = db.scalars(select(VacancyAssignment).join(Vacancy, Vacancy.id == VacancyAssignment.vacancy_id).where(
        VacancyAssignment.user_id == user_id,
        or_(Vacancy.created_by_id.is_(None), Vacancy.created_by_id != user_id),
    ))
    for row in list(rows):
        soft_delete(db, row)
    db.flush()
