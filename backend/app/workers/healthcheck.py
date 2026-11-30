"""Health means this live process recently contacted the migrated database."""
import json
import os
from pathlib import Path

from app.core.config import get_settings
from app.core.security import aware
from app.crud import jobs as store
from app.db.session import session_scope, dispose_engine


def healthy():
    try:
        settings = get_settings()
        data = json.loads(Path(settings.worker_health_file).read_text())
        if not isinstance(data["pid"], int) or data["pid"] <= 1 or not isinstance(data["worker_id"], int):
            return False
        os.kill(data["pid"], 0)
        with session_scope() as db:
            row = store.worker(db, data["worker_id"])
            return row is not None and row.status == "running" and 0 <= (store.clock(db) - aware(row.last_seen_at)).total_seconds() <= settings.worker_health_seconds
    except Exception:
        return False


if __name__ == "__main__":
    try:
        raise SystemExit(0 if healthy() else 1)
    finally:
        dispose_engine()
