"""Receipt is separate from interpretation; DISC and IQ use the built-in questionnaire and test."""
from app.crud import assessments, documents, disc, iq, jobs
from app.services import application_policy


def status(db, application_id):
    application = documents.application(db, application_id)
    if application and application.candidate_user_id is None and application.external_name:
        # External screening needs only the resume. DISC and IQ are optional (via an assessment link),
        # so they are reported as received when completed but never counted as missing.
        received = {"resume": bool(documents.versions(db, application_id))}
        processing = {}
        if (disc_result := disc.submission(db, application_id)) is not None:
            received["disc"] = True
            report = disc.report(db, disc_result.id)
            job = jobs.get(db, report.job_id) if report and report.job_id else None
            processing["disc"] = "succeeded" if report and report.commentary else job.status if job else "awaiting_commentary"
        if iq.submission(db, application_id) is not None:
            received["iq"] = True
            processing["iq"] = "succeeded"
        return {"complete": received["resume"], "received": received, "missing": [] if received["resume"] else ["resume"], "processing": processing}
    builtin = application_policy.result(db,application,"disc") if application else disc.submission(db,application_id)
    received = {"resume":bool(documents.versions(db,application_id)),"disc":builtin is not None}
    processing = {"disc":"not_submitted"}
    if builtin is not None:
        report = disc.report(db,builtin.id)
        job = jobs.get(db,report.job_id) if report and report.job_id else None
        processing["disc"] = "succeeded" if report and report.commentary else job.status if job else "awaiting_commentary"
    submission = assessments.latest_submission(db,application_id,"iq")
    builtin_iq = application_policy.result(db,application,"iq") if application else iq.submission(db,application_id)
    received["iq"] = builtin_iq is not None or submission is not None
    state = "not_uploaded"
    if builtin_iq is not None:
        state = "succeeded"  # Scored on receipt; legacy uploads below still need interpretation.
    elif submission is not None:
        history = assessments.jobs(db,submission.id)
        job = history[0] if history else None
        state = job.status if job else "awaiting_staff"
        if job and state == "succeeded":
            report = assessments.extracted(db,job.id)
            explanation = assessments.explanation(db,job.id)
            if not report or report.data.get("status") != "readable" or not explanation:
                state = "needs_review"
    processing["iq"] = state
    missing = [kind for kind,present in received.items() if not present]
    return {"complete":not missing,"received":received,"missing":missing,"processing":processing}
