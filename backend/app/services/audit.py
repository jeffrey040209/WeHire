"""Deterministic, append-only audit references. No prompts, payloads or exception text."""
from app.crud import audit as _persistence

ACTIONS = frozenset({"ai.model_changed","ai.model_settings_changed","account.profile_updated","account.photo_updated","account.photo_removed","account.password_changed","account.session_ended","account.sessions_ended","account.data_exported","account.closed","account.notifications_updated","external.resume_uploaded","external.name_from_resume","external.resume_removed","discovery.queued", "discovery.completed", "candidate.retrieval_preview", "candidate.indexed", "assistant.conversation_created", "assistant.answered", "assistant.action_confirmed", "assistant.action_dismissed", "assessment.submitted", "assessment.interpreted", "salary.researched", "salary.dismiss", "salary.apply", "draft.proposal_saved", "draft.applied", "interview.saved", "library.uploaded", "library.archived", "library.reindex_requested", "library.indexed", "library.retrieved","review.recommended", "review.validated", "review.decided", "pipeline.created", "pipeline.advanced", "application.configuration_bound", "eligibility.answers_submitted", "eligibility.evaluated", "eligibility.answers_replayed", "questionnaire.drafted", "questionnaire.published", "application.self_applied", "application.reused", "worker.started", "worker.stopped", "job.enqueued", "job.enqueue_replayed", "job.started", "job.retry_scheduled",
    "vacancy.intake_closed", "vacancy.intake_reopened",
    "interview.scheduled", "interview.updated", "interview.email_drafted", "interview.email_sent", "interview.documents_updated",
    "interview.cancelled", "interview.prep_edited", "interview.competencies_saved", "interview.competencies_approved", "interview.feedback_form_chosen", "interview.decided", "offer.saved", "offer.attachment_added", "offer.attachment_removed", "offer.sent", "offer.responded", "interview.feedback_saved", "interview.feedback_submitted", "interview.feedback_link_created", "interview.feedback_link_emailed", "interview.feedback_link_revoked", "interview.feedback_link_days_changed", "interview.competencies_updated", "interview.questions_saved", "google.connected", "google.disconnected",
    "job.succeeded", "job.failed", "job.lease_expired", "vacancy.created", "vacancy.brief_saved",
    "vacancy.draft_created", "vacancy.context_selected", "vacancy.context_removed", "vacancy.knowledge_added", "vacancy.knowledge_removed", "vacancy.context_repinned", "vacancy.approved", "vacancy.draft_discarded", "vacancy.type_changed", "interview.copied", "vacancy.archived", "scorecard.proposal_saved", "scorecard.applied", "resume.matching_saved", "resume.comparison_saved", "resume.comparison_reused", "review.recommendation_reused", "review.validation_reused", "review.level_compared", "review.level_changed", "resume.evidence_saved", "resume.submitted", "resume.replaced", "resume.upload_replayed", "resume.duplicate_received", "external.assessment_invite_created"})
STATES = frozenset({"queued", "running", "succeeded", "failed"})
REASONS = frozenset({"discovery_disabled", "research_configuration", "research_budget", "research_temporary", "research_request", "research_response", "research_interrupted", "draft_inputs_changed", "rag_inputs_unavailable", "rag_parse_failed", "rag_invalid_vectors", "rag_embedding_failed","demo_transient", "demo_failed", "handler_unavailable", "invalid_payload",
    "lease_expired", "scope_revoked", "cancelled", "task_timeout", "worker_shutdown", "execution_failed", "llm_logging_failed", "llm_call_conflict", "provider_configuration", "provider_request", "provider_temporary", "invalid_model_output", "document_unavailable", "parse_failed", "source_limit", "ocr_unavailable", "ocr_page_limit", "render_failed", "unreadable_scan", "no_source_text"})


def record(db, action, *, actor_id=None, vacancy_id=None, application_id=None, configuration_id=None,
           job_id=None, worker_id=None, from_state=None, to_state=None, attempt=None, reason_code=None,
           diagnostic=None):
    if action not in ACTIONS or (reason_code is not None and reason_code not in REASONS):
        raise ValueError("Unsupported audit event")
    if any(s is not None and s not in STATES for s in [from_state, to_state]):
        raise ValueError("Unsupported audit state")
    _persistence.add_record(db, _persistence.build_auditevent(action=action, actor_user_id=actor_id, vacancy_id=vacancy_id,
        application_id=application_id, configuration_id=configuration_id, job_id=job_id,
        worker_id=worker_id, from_state=from_state, to_state=to_state, attempt=attempt, reason_code=reason_code,
        # Built by app.workers.diagnostics (value-free); only on job failure/retry events.
        diagnostic=diagnostic if isinstance(diagnostic, dict) else None))


def job_event(db, job, action, *, from_state=None, reason_code=None, diagnostic=None):
    record(db, action, actor_id=job.requested_by_id, vacancy_id=job.vacancy_id,
        application_id=job.application_id, job_id=job.id, worker_id=job.worker_id,
        from_state=from_state, to_state=job.status, attempt=job.attempts, reason_code=reason_code,
        diagnostic=diagnostic)
