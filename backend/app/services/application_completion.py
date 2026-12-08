"""Upload receipt and interpretation progress are separate application states."""
from app.crud import assessments, documents


def status(db, application_id):
    received = {"resume": bool(documents.versions(db, application_id))}
    processing = {}
    for kind in ("disc", "iq"):
        submission = assessments.latest_submission(db, application_id, kind)
        received[kind] = submission is not None
        state = "not_uploaded"
        if submission is not None:
            history = assessments.jobs(db, submission.id)
            job = history[0] if history else None
            state = job.status if job else "awaiting_staff"
            if job and state == "succeeded":
                report = assessments.extracted(db, job.id)
                explanation = assessments.explanation(db, job.id)
                # A completed job must not imply that an unreadable/wrong report was interpreted.
                if not report or report.data.get("status") != "readable" or not explanation:
                    state = "needs_review"
        processing[kind] = state
    missing = [kind for kind, present in received.items() if not present]
    return {"complete": not missing, "received": received, "missing": missing,
            "processing": processing}
