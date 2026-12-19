"""Domain persistence helpers; callers own decisions and transactions."""
from sqlalchemy import select
from app.models import Role, UserRole, AuthSession, User, Vacancy, VacancyAssignment, Administrator, AdminSetup


def role_by_name(db, name):
    return db.scalar(select(Role).where(Role.name == name))

def role_link_with_history(db, user, role):
    return db.scalar(select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == role.id).execution_options(include_deleted=True))

def role_names_with_history(db, user):
    return db.scalars(select(Role.name).join(UserRole).where(
            UserRole.user_id == user.id,
        ).execution_options(include_deleted=True))

def make_user_role(**values):
    return UserRole(**values)

def add_record(db, record):
    return db.add(record)

def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)


def user_by_email(db, email):
    return db.scalar(select(User).where(User.email == email))

def candidate_role_id(db):
    return db.scalar(select(Role.id).where(Role.name == "candidate"))

def reserved_email_id(db, email):
    return db.scalar(select(User.id).where(User.email == email).execution_options(include_deleted=True))

def session_for_token(db, token_hash):
    return db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))


def make_session(**values):
    return AuthSession(**values)

def make_user(**values):
    return User(**values)


def assigned_vacancies(db, user_id):
    return db.scalars(select(Vacancy).join(VacancyAssignment).where(
            VacancyAssignment.user_id == user_id,
        ).order_by(Vacancy.title))


def setup_state(db):
    return db.scalar(select(AdminSetup).where(AdminSetup.id == 1).execution_options(include_deleted=True))

def lock_setup_state(db):
    return db.scalar(select(AdminSetup).where(AdminSetup.id == 1).execution_options(include_deleted=True).with_for_update())

def make_administrator(**values):
    return Administrator(**values)

def administrator_history_id(db):
    return db.scalar(select(Administrator.id).execution_options(include_deleted=True).limit(1))



def assign_values(record, fields, values):
    for field, value in zip(fields, values, strict=True):
        setattr(record, field, value)
