"""Seed the first HR administrator on a fresh database, instead of the /setup page.

Run from backend/ after migrations: uv run --locked python -m scripts.seed_admin
Safe on every deploy: once any administrator has existed it does nothing and exits 0.
Never promotes an existing account and never prints the password.
"""
import sys
from app.db.session import session_scope
from app.services import setup

# The first administrator signs in with this email and password. They are committed with this file,
# so change the password after first sign-in (Settings → Security).
ADMIN_EMAIL = "jeffrey@webyte.com"
ADMIN_PASSWORD = "888888"


def seed(db, email, password):
    """Create the first administrator unless setup is already done. Returns "created" or "skipped"."""
    if setup.completed(db):
        return "skipped"
    try:
        setup.create_first_admin(db, email, password)
    except setup.SetupError as error:
        # Another deploy may have seeded it at the same moment.
        if error.status == 409 and setup.completed(db):
            return "skipped"
        raise
    return "created"


def main():
    with session_scope() as db:
        try:
            result = seed(db, ADMIN_EMAIL, ADMIN_PASSWORD)
        except setup.SetupError as error:
            print(f"Could not seed the first administrator: {error}", file=sys.stderr)
            return 1
    print("Created the first administrator." if result == "created" else "An administrator already exists; nothing to seed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
