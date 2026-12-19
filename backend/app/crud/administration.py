"""Domain persistence helpers; callers own decisions and transactions."""
import re
from sqlalchemy import func, or_, select, update
from app.models import Administrator, AdminSetup, AuthSession, Role, User, UserRole, Vacancy, VacancyAssignment
from app.db.soft_delete import soft_delete


def record_by_id(db, archived, identifier, model):
    return db.scalar(select(model).where(model.id == identifier).execution_options(include_deleted=archived))

def page_count(db, include_archived, statement):
    return db.scalar(select(func.count()).select_from(statement.subquery()).execution_options(include_deleted=include_archived))

def lock_setup_state(db):
    return db.scalar(select(AdminSetup).where(AdminSetup.id == 1).execution_options(include_deleted=True).with_for_update())

def administrator_for_user(db, user_id):
    return db.scalar(select(Administrator).where(Administrator.user_id == user_id))

def add_record(db, record):
    return db.add(record)

def revoke_user_sessions(db, user_id, revoked_at):
    return db.execute(update(AuthSession).where(AuthSession.user_id == user_id).values(revoked_at=revoked_at))

def user_role_by_name(db, user_id, role):
    return db.scalar(select(UserRole).join(Role).where(UserRole.user_id == user_id, Role.name == role))

def assignment_with_history(db, user, payload):
    return db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id == user.id,
            VacancyAssignment.vacancy_id == payload.vacancy_id).execution_options(include_deleted=True))

def administrator_id(db, user):
    return db.scalar(select(Administrator.id).where(Administrator.user_id == user.id))

def page_rows(db, include_archived, offset, limit, statement, model):
    return db.scalars(statement.order_by(model.id).limit(limit).offset(offset).execution_options(include_deleted=include_archived))

def active_administrator_count(db):
    return db.scalar(select(func.count()).select_from(Administrator).join(User).where(User.is_active.is_(True)))

def active_hr_count(db):
    return db.scalar(select(func.count(func.distinct(User.id))).select_from(User).join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id).where(Role.name == "hr", User.is_active.is_(True)))

def record_count(db, model):
    return db.scalar(select(func.count()).select_from(model))

def reserved_email_id(db, email):
    return db.scalar(select(User.id).where(User.email == email).execution_options(include_deleted=True))

def make_administrator(**values):
    return Administrator(**values)

def administrator_with_history(db, user):
    return db.scalar(select(Administrator).where(Administrator.user_id == user.id).execution_options(include_deleted=True))


def make_user(**values):
    return User(**values)

def make_assignment(**values):
    return VacancyAssignment(**values)

def assign_value(record, fields, value):
    for field in fields:
        setattr(record, field, value)

def archive_record(db, record):
    soft_delete(db, record)


def user_statement(q, kind):
    statement = select(User)
    if q:
        full = func.concat(func.coalesce(User.first_name, ""), " ", func.coalesce(User.last_name, ""))
        matches = [column.icontains(q, autoescape=True) for column in (User.email, full, User.phone)]
        # Phones are stored formatted (+60 11-0000 0000), so also match the digits however they are typed.
        digits = re.sub(r"\D", "", q)
        if len(digits) >= 4 and not re.search(r"[A-Za-z@]", q):
            bare = User.phone
            for character in (" ", "-", "(", ")", "+"):
                bare = func.replace(bare, character, "")
            matches.append(bare.contains(digits[1:] if digits.startswith("0") else digits, autoescape=True))
        statement = statement.where(or_(*matches))
    if kind != "all":
        names = ["candidate"] if kind == "candidate" else ["hr", "hiring_manager"]
        statement = statement.where(User.id.in_(select(UserRole.user_id).join(Role).where(Role.name.in_(names))))
    return statement


def vacancy_statement(q):
    statement = select(Vacancy)
    if q:
        statement = statement.where(Vacancy.title.icontains(q, autoescape=True))
    return statement


def record_statement(model):
    return select(model)


def active_statement(statement, model, include_archived):
    if not include_archived:
        statement = statement.where(model.deleted_at.is_(None))
    return statement
