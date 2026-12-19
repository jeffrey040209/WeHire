from app.crud import identity as _persistence, vacancy_access


ROLES = {"hr", "hiring_manager", "candidate"}


def add_role(db, user, name):
    if name not in ROLES or not user.is_active or user.deleted_at is not None:
        raise ValueError("Choose a valid role and an active account.")
    # Preserve the candidate/staff account boundary even after a role is archived.
    history = set(_persistence.role_names_with_history(db, user))
    if history and ((name == "candidate") != ("candidate" in history)):
        raise ValueError("Candidate and staff roles must use separate accounts.")
    role = _persistence.role_by_name(db, name)
    if role is None:
        raise ValueError("Apply migrations and use a non-deleted role.")
    link = _persistence.role_link_with_history(db, user, role)
    if link:
        _persistence.assign_value(link, ('deleted_at',), None)
    else:
        _persistence.add_record(db, _persistence.make_user_role(user_id=user.id, role_id=role.id))
    if name == "hr":
        # HR is the highest access level: every vacancy and its applications.
        db.flush()
        vacancy_access.grant_hr(db, user.id)

