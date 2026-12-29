"""The first HR administrator, created once: by the token-protected /setup page or the seed command."""
from email_validator import EmailNotValidError
from sqlalchemy.exc import IntegrityError
from app.core.security import normalize_email, now, password_hasher
from app.crud import identity as _persistence
from app.services.identity import add_role

PASSWORD_LENGTH = (6, 128)


class SetupError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def completed(db):
    """Setup is done once it was marked complete or any administrator has ever existed (even archived)."""
    state = _persistence.setup_state(db)
    return (state is not None and (state.completed_at is not None or state.deleted_at is not None)) or (
        _persistence.administrator_history_id(db) is not None)


def create_first_admin(db, email, password):
    """Create and commit the first HR administrator. Never promotes an existing account."""
    # Lock a seeded singleton, not an absent user row, to serialize concurrent setup.
    state = _persistence.lock_setup_state(db)
    if state is None:
        raise SetupError(503, "Apply database migrations before initial setup")
    if state.completed_at is not None or state.deleted_at is not None or _persistence.administrator_history_id(db) is not None:
        raise SetupError(409, "Initial setup has already been completed")
    try:
        email = normalize_email(email)
    except EmailNotValidError:
        raise SetupError(422, "Enter a valid email address") from None
    if not PASSWORD_LENGTH[0] <= len(password) <= PASSWORD_LENGTH[1]:
        raise SetupError(422, f"Use a password of {PASSWORD_LENGTH[0]} to {PASSWORD_LENGTH[1]} characters")
    if _persistence.reserved_email_id(db, email) is not None:
        raise SetupError(409, "Account already exists; use a new administrator account email")
    user = _persistence.make_user(email=email, password_hash=password_hasher.hash(password))
    _persistence.add_record(db, user)
    db.flush()
    add_role(db, user, "hr")
    _persistence.add_record(db, _persistence.make_administrator(user_id=user.id))
    _persistence.assign_value(state, ('completed_at',), now())
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise SetupError(409, "Setup could not be completed; refresh and try again") from None
    return user
