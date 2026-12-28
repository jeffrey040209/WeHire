from sqlalchemy import select

from app.models import (Application, GoogleConnection, Interview, InterviewFeedbackForm, InterviewPrep, Role, ScreeningDecision,
    StaffSignature, User, UserRole, Vacancy, VacancyAssignment)


def for_application(db, app_id):
    return list(db.scalars(select(Interview).where(Interview.application_id == app_id).order_by(Interview.starts_at, Interview.id)))


def get(db, interview_id, *, lock=False):
    statement = select(Interview).where(Interview.id == interview_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def add(db, **values):
    row = Interview(**values)
    db.add(row)
    db.flush()
    return row


def latest_decision(db, app_id):
    return db.scalar(select(ScreeningDecision.outcome).where(ScreeningDecision.application_id == app_id)
        .order_by(ScreeningDecision.id.desc()).limit(1))


def candidate(db, application):
    """(name, email, phone) of a portal account or an external resume."""
    if application.candidate_user_id:
        user = db.get(User, application.candidate_user_id)
        name = " ".join(p for p in (user.first_name, user.last_name) if p) if user else ""
        return name or (user.email if user else ""), user.email if user else None, user.phone if user else None
    return application.external_name or "", application.external_email, application.external_phone


def vacancy_staff(db, vacancy_id):
    """Staff with access to the vacancy, for the interviewer picker: (user, role names)."""
    rows = db.execute(select(User, Role.name).join(VacancyAssignment, VacancyAssignment.user_id == User.id)
        .join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id)
        .where(VacancyAssignment.vacancy_id == vacancy_id, User.is_active.is_(True), Role.name.in_(("hr", "hiring_manager")))
        .order_by(User.id)).all()
    found = {}
    for user, role in rows:
        found.setdefault(user.id, (user, set()))[1].add(role)
    return list(found.values())


def signature(db, user_id):
    return db.scalar(select(StaffSignature).where(StaffSignature.user_id == user_id))


def save_signature(db, user_id, values):
    row = db.scalar(select(StaffSignature).where(StaffSignature.user_id == user_id).execution_options(include_deleted=True))
    if row is None:
        row = StaffSignature(user_id=user_id, **values)
        db.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
        row.deleted_at = None
    db.flush()
    return row


def connection(db, user_id):
    return db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user_id))


def save_connection(db, user_id, values):
    row = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user_id).execution_options(include_deleted=True))
    if row is None:
        row = GoogleConnection(user_id=user_id, **values)
        db.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
        row.deleted_at = None
    db.flush()
    return row


def listing(db, user_id, limit=200):
    """Interviews on vacancies the user can see, with their application and vacancy, soonest first."""
    return db.execute(select(Interview, Application, Vacancy).join(Application, Application.id == Interview.application_id)
        .join(Vacancy, Vacancy.id == Interview.vacancy_id)
        .where(Interview.vacancy_id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)))
        .order_by(Interview.starts_at, Interview.id).limit(limit)).all()


def user(db, user_id):
    return db.get(User, user_id)


def prep(db, app_id, *, lock=False):
    """The application's prep-sheet questions (one row per application)."""
    statement = select(InterviewPrep).where(InterviewPrep.application_id == app_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def feedback_form(db, interview_id):
    """The interview's chosen feedback form, or None before staff choose one."""
    return db.scalar(select(InterviewFeedbackForm).where(InterviewFeedbackForm.interview_id == interview_id,
                                                         InterviewFeedbackForm.deleted_at.is_(None)))


def add_prep(db, **values):
    row = InterviewPrep(**values)
    db.add(row)
    db.flush()
    return row
