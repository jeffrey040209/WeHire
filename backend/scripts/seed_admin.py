"""Seed the first HR administrator on a fresh database, instead of the /setup page.

Run from backend/ after migrations: uv run --locked python -m scripts.seed_admin
Reads SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD. Safe on every deploy: once any administrator has existed it
does nothing and exits 0. Never promotes an existing account and never prints the password.
"""
import sys
from app.core.config import get_settings
from app.db.session import session_scope
from app.services import setup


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
    settings = get_settings()
    with session_scope() as db:
        if setup.completed(db):
            print("An administrator already exists; nothing to seed.")
            return 0
        if not settings.seed_admin_email or settings.seed_admin_password is None:
            print("Set SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD to seed the first administrator.", file=sys.stderr)
            return 1
        try:
            result = seed(db, settings.seed_admin_email, settings.seed_admin_password.get_secret_value())
        except setup.SetupError as error:
            print(f"Could not seed the first administrator: {error}", file=sys.stderr)
            return 1
    print("Created the first administrator." if result == "created" else "An administrator already exists; nothing to seed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
