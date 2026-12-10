"""Explicit, bounded, resumable queue-only backfill. Never runs on startup or migration.

Run from backend/: uv run --locked python -m scripts.backfill_candidate_evidence --staff-id ID
This queues existing extracted facts only; no parsing/LLM extraction or model calls here.
"""
import argparse
import json
from app.core.config import get_settings
from app.crud import candidate_discovery as store
from app.db.session import session_scope
from app.services import candidate_discovery as discovery, jobs


def page(db, staff_id, after, limit, run_key):
    discovery.staff(db, staff_id)
    ids = store.backfill_page(db, staff_id, after, limit)
    queued = 0
    for identifier in ids:
        # Stable per-run, profile-aware key. Repeating a page safely replays existing jobs.
        signature = jobs.digest(json.dumps(discovery.profile(get_settings()), sort_keys=True))[:16]
        result = discovery.enqueue(db, staff_id, identifier, f"candidate-backfill:{run_key}:{identifier}:{signature}")
        queued += not result["replayed"]
    db.commit()
    return {"queued": queued, "examined": len(ids), "next_after": ids[-1] if ids else after,
        "more_possible": len(ids) == limit}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staff-id", type=int, required=True, help="Active assigned staff identity; no admin bypass")
    parser.add_argument("--after", type=int, default=0, help="Last completed extraction cursor")
    parser.add_argument("--limit", type=int, default=100, help="Queue one page (1-500), then exit")
    parser.add_argument("--run-key", default="initial", help="Keep stable when resuming; change intentionally to retry failed work")
    args = parser.parse_args()
    if args.staff_id <= 0 or args.after < 0 or not 1 <= args.limit <= 500 or not 1 <= len(args.run_key) <= 40:
        parser.error("Invalid bounded backfill arguments")
    with session_scope() as db:
        print(json.dumps(page(db, args.staff_id, args.after, args.limit, args.run_key)))


if __name__ == "__main__":
    main()
