"""Independent per-call transactions. No payloads, prompts, credentials or lease authority in outcomes.

The one exception is llm_run_logs: a developer debugging copy of each request and raw response,
written best-effort in its own transaction and never returned by any API.
"""
import json
from sqlalchemy.exc import SQLAlchemyError
from app.crud import llm_calls as _persistence
import re
from app.core.datetime_display import display_datetime
from app.core.security import aware
from app.services.salary_scoring import CITATION_REASONS
from app.crud import llm_calls as store
from app.crud.jobs import clock
# Module-qualified: jobs imports this module, and the registry imports jobs back.
from app.services import jobs
from app.workers import handlers

TOKEN_FIELDS=("input_tokens","output_tokens","total_tokens")
SAFE_ERRORS=frozenset({"provider_configuration","provider_temporary","provider_request","invalid_model_output",
                      "call_interrupted","call_execution_failed"})


DIAGNOSTIC_TYPES = frozenset({"disc_factor_not_allowed", "disc_duplicate_factor", "missing", "extra_forbidden", "string_type", "string_too_short",
    "string_too_long", "list_type", "too_short", "too_long", "int_type", "int_parsing", "greater_than",
    "literal_error", "model_type", "json_invalid", "value_error", "duplicate_citation", "invalid_citation",
    "duplicate_item", "question_count_mismatch", "invalid_level", "duplicate_question", "invalid_criterion_id",
    "weights_not_100", "duplicate_name", "missing_anchor", "duplicate_anchor", "invalid_review_note",
    "unsupported_role_details", "unsupported_salary", "unsupported_project_tech", "threshold_mismatch", "level_mismatch", "invalid_model_output", "unknown_chunk_id", "quote_not_found", "unknown_salary_source", "duplicate_salary_source", "salary_quote_not_found", "unsupported_salary_amount", "unsupported_salary_currency", "unsupported_salary_period", "unsupported_salary_basis",
    "decimal_parsing", "decimal_type", "decimal_max_digits", "decimal_max_places", "string_pattern_mismatch",
    "bool_type", "bool_parsing", "less_than_equal", "greater_than_equal", "dict_type", "invalid_image_reference", "assistant_duplicate_reference", "assistant_unknown_reference",
    "assistant_references_required", "assistant_references_not_allowed", "assistant_links_not_allowed",
    "assistant_tool_budget_exceeded", "assistant_duplicate_tool_call", "assistant_unknown_tool", "assistant_structured_answer_required",
    "assistant_mixed_answer_tools", "assistant_native_response_invalid",
    "missing_salary_proposal", "proposal_unit_mismatch", "unsupported_proposal_source", "insufficient_proposal_sources",
    *CITATION_REASONS})
DIAGNOSTIC_FIELDS = frozenset({"criteria", "anchors", "weight", "mandatory_rules", "name", "rating", "description",
    "requirement", "unsupported_requirements", "missing_evidence_policy", "intern", "junior", "senior", "lead", "manager", "level_plans", "expectations", "overview", "profile", "alignment", "summary", "strengths", "considerations", "interview_questions", "advisory_only", "work_preferences", "career_exploration", "reflection_questions", "self_reflection_only", "theme", "factors", "activities", "example_roles", "illustrative_only", "proposal", "source_ids", "kind", "answer", "reference_ids", "limit", "offset", "vacancy_id", "application_id", "recommendation", "decision", "start_date", "end_date", "title", "about_role", "responsibilities", "essential_requirements",
    "desirable_requirements", "role_details", "seniority", "title", "about_role", "requirements", "nice_to_have",
    "tech_stack", "employment_details", "benefits", "levels", "level", "min_years", "min_experience_years", "min_cgpa",
    "salary_min", "salary_max", "salary_currency", "salary_period", "responsibilities", "location", "employment_type", "work_mode",
    "salary_range", "minimum", "maximum", "currency", "period",
    "project_tech_stack", "common_tech_stack", "skill_tags", "evidence", "source_id", "basis", "comparable",
    "reason", "summary", "limitations", "status", "transcriptions", "fields", "image", "text", "label", "value",
    "summary_sentences", "highlights",
    "assumptions", "missing_details", "citations", "chunk_id", "quote", "questions", "question",
    "topic", "purpose", "criterion_ids", "expected_indicators", "follow_ups"})


def safe_validation_errors(errors):
    """Persist only bounded code-controlled diagnostics, never values or error messages."""
    if not isinstance(errors, list):
        return None
    result = []
    for item in errors[:20]:
        if not isinstance(item, dict):
            continue
        code = item.get("type")
        entry = {"type": code if isinstance(code, str) and code in DIAGNOSTIC_TYPES else "invalid_model_output"}
        path = item.get("path")
        if isinstance(path, (list, tuple)):
            entry["path"] = [part if (type(part) is int and 0 <= part <= 10000) or
                (isinstance(part, str) and part in DIAGNOSTIC_FIELDS) else "unknown_field" for part in path[:12]]
        result.append(entry)
    return result


def bounded_detail(detail):
    """error_detail is built by app.workers.diagnostics.describe (value-free); bound its size."""
    if not isinstance(detail, dict):
        return None
    if len(json.dumps(detail)) > 8000:
        detail = {key: value for key, value in detail.items() if key not in {"frames", "caused_by"}}
    return detail


def failure_reason(detail):
    """The most specific allowlisted reason code for staff-facing views (no code locations)."""
    if not isinstance(detail, dict):
        return None
    for item in (detail, detail.get("caused_by") or {}):
        if isinstance(item, dict) and isinstance(item.get("detail"), str):
            return item["detail"]
    for item in (detail.get("caused_by") or {}, detail):
        if isinstance(item, dict) and isinstance(item.get("reason_code"), str):
            return item["reason_code"]
    return None


class CallLoggingError(Exception):
    """Safe worker-facing failure. Never include a DB exception or request data."""
    def __init__(self, code="llm_logging_failed"):
        self.code=code
        super().__init__(code)


def nonnegative_integer(value):
    return value if type(value) is int and 0 <= value <= 9223372036854775807 else None


def safe_identifier(value):
    return value if isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,200}",value) else None


def response_metadata(data, header_request_id=None):
    # Explicit scalar allowlist: never store arbitrary provider response fields.
    data=data if isinstance(data,dict) else {}
    usage=data.get("usage");usage=usage if isinstance(usage,dict) else {}
    return {"provider_request_id":safe_identifier(data.get("id")) or safe_identifier(data.get("request_id")) or safe_identifier(header_request_id),
        "returned_model":safe_identifier(data.get("model")),
        "input_tokens":nonnegative_integer(usage.get("prompt_tokens")),
        "output_tokens":nonnegative_integer(usage.get("completion_tokens")),
        "total_tokens":nonnegative_integer(usage.get("total_tokens"))}


MAX_LOG_STRING=20000
MAX_LOG_BYTES=2_000_000


def debug_payload(value):
    """JSON-safe copy for llm_run_logs: inline images become a size note and oversized text is cut."""
    def clean(item, limit):
        if isinstance(item,dict):
            return {str(key):clean(val,limit) for key,val in item.items()}
        if isinstance(item,(list,tuple)):
            return [clean(val,limit) for val in item]
        if isinstance(item,str):
            if item.startswith("data:") and ";base64," in item[:100]:
                return f"[inline {item[5:item.find(';')] or 'data'} omitted, {len(item)} characters]"
            return item if limit is None or len(item)<=limit else item[:limit]+f"… [cut, {len(item)} characters]"
        return item if item is None or isinstance(item,(bool,int,float)) else str(item)
    result=clean(value,None)
    if len(json.dumps(result,ensure_ascii=False,default=str))>MAX_LOG_BYTES:
        result=clean(value,MAX_LOG_STRING)
    return result


class Recorder:
    def __init__(self, sessions, lease):
        self.sessions,self.lease=sessions,lease

    def start(self, snapshot, number, parent_id=None, *, agent_name="scorecard_drafting", purpose=None):
        if agent_name not in {"disc_profile", "disc_fit", "candidate_discovery", "scorecard_drafting", "evidence_extraction", "resume_ocr", "clarification", "matching", "recommendation", "quality_validation", "vacancy_drafting", "interview_drafting", "salary_research", "assessment_ocr", "disc_interpretation", "iq_interpretation", "staff_assistant", "job_ad_import", "experience_relevance", "interview_prep", "interview_questions"}:
            raise CallLoggingError("llm_call_conflict")
        if purpose not in {None, "tool_selection", "recommendation", "validation", "matching", "extraction", "transcription", "generation", "revision", "relevance", "repair"}:
            raise CallLoggingError("llm_call_conflict")
        try:
            with self.sessions() as db:
                # Match configuration workflows: vacancy -> job -> accounting row.
                # Inserting FK references while holding only the job lock could
                # otherwise deadlock with concurrent proposal application.
                vacancy_id=_persistence.job_vacancy_id(db, self.lease.job_id)
                if vacancy_id is not None:
                    _persistence.lock_vacancy(db, vacancy_id)
                job,_=jobs.owned(db,self.lease)
                if job is None: raise handlers.LeaseLost()
                if parent_id is not None:
                    parent=store.get(db,parent_id)
                    if parent is None or parent.job_id!=job.id or parent.attempt!=self.lease.attempt or parent.call_number!=number-1:
                        raise CallLoggingError("llm_call_conflict")
                identifier=store.insert_once(db,{"job_id":job.id,"attempt":self.lease.attempt,
                    "agent_name":agent_name,"call_number":number,
                    "call_purpose":purpose or ("revision" if snapshot.parent_job_id else "generation"),
                    "parent_call_id":parent_id,"configuration_id":snapshot.configuration_id,"source_revision":snapshot.source_revision,
                    "provider":snapshot.provider,"requested_model":snapshot.model,
                    "status":"started","validation_status":"pending","started_at":clock(db)})
                if identifier is None: raise CallLoggingError("llm_call_conflict")
                db.commit()
                return identifier
        except SQLAlchemyError:
            raise CallLoggingError() from None

    def response(self, identifier, data, header_request_id=None):
        self._write(identifier,response_metadata(data,header_request_id),response=True)

    def payload(self, identifier, request, response, http_status=None, error=None):
        """Store the debugging copy of one call; any failure is the caller's to ignore."""
        with self.sessions() as db:
            record=store.get(db,identifier)
            if record is None or record.job_id!=self.lease.job_id or record.attempt!=self.lease.attempt:
                raise CallLoggingError("llm_call_conflict")
            store.add_run_log(db,{"llm_call_id":identifier,"agent_name":record.agent_name,"http_status":http_status if type(http_status) is int else None,
                "error":error if isinstance(error,str) else None,
                "request_payload":debug_payload(request),"response_payload":debug_payload(response) if response else None})
            db.commit()

    def finish(self, identifier, status, validation, error_code, duration_ms, *, validation_errors=None, error_detail=None):
        failed = bool(error_code) or validation == "failed"
        self._write(identifier,{"status":status,"validation_status":validation,
            "error_code":error_code if error_code in SAFE_ERRORS else "call_execution_failed" if error_code else None,
            "duration_ms":nonnegative_integer(duration_ms),
            "validation_errors":safe_validation_errors(validation_errors) if validation == "failed" else None,
            "error_detail":bounded_detail(error_detail) if failed else None},response=False)

    def _write(self, identifier, values, *, response):
        # Intentionally NO lease check: a billable response may arrive after lease expiry.
        try:
            with self.sessions() as db:
                record=store.get(db,identifier,lock=True)
                if record is None or record.job_id!=self.lease.job_id or record.attempt!=self.lease.attempt:
                    raise CallLoggingError("llm_call_conflict")
                if record.status in {"completed","failed"} or (response and record.response_received_at is not None):
                    return  # Idempotent duplicate callback; immutable first observation wins.
                current=clock(db)
                for key,value in values.items():_persistence.set_field(record,key,value)
                if response:
                    _persistence.assign_value(record, ('response_received_at',), current)
                    if record.status != "interrupted":_persistence.assign_value(record, ('status',), "received")
                else:_persistence.assign_value(record, ('completed_at',), current)
                db.commit()
        except SQLAlchemyError:
            raise CallLoggingError() from None


def interrupt_open(db, job_id, attempt):
    # Runs inside short job recovery/failure transactions; never discards known usage.
    for record in store.open_for_attempt(db,job_id,attempt):
        current=clock(db)
        _persistence.assign_values(record, ('status', 'validation_status', 'error_code'), ('interrupted', 'not_run', 'call_interrupted'))
        _persistence.assign_value(record, ('completed_at',), current)
        _persistence.assign_value(record, ('duration_ms',), max(0,int((current-aware(record.started_at)).total_seconds()*1000)))


def consistent(record):
    if all(getattr(record,k) is not None for k in ("input_tokens","output_tokens","total_tokens")):
        if record.input_tokens+record.output_tokens!=record.total_tokens:return False
    return True if all(getattr(record,k) is not None for k in ("input_tokens","output_tokens","total_tokens")) else None


def summary(db, job_id):
    rows=store.for_job(db,job_id)
    counts={key:sum(getattr(r,key) is None for r in rows) for key in TOKEN_FIELDS}
    totals={key:sum(values) if (values:=[getattr(r,key) for r in rows if getattr(r,key) is not None]) else None for key in TOKEN_FIELDS}
    fields=("id","job_id","attempt","agent_name","call_number","call_purpose","parent_call_id","configuration_id",
        "source_revision","provider","requested_model","returned_model","provider_request_id",
        "status","validation_status","error_code","validation_errors","duration_ms",*TOKEN_FIELDS)
    return {"llm_calls":[{**{key:getattr(r,key) for key in fields},"usage_consistent":consistent(r),
        "failure_reason":failure_reason(r.error_detail),
        **{key:display_datetime(getattr(r,key)) for key in ("started_at","response_received_at","completed_at","created_at","updated_at")}}
        for r in rows],"llm_usage":{"call_count":len(rows),"reported_totals":totals,
        "unknown_usage_calls":sum(any(getattr(r,k) is None for k in ("input_tokens","output_tokens","total_tokens")) for r in rows),
        "unknown_by_field":counts,"in_progress_calls":sum(r.status in {"started","received"} for r in rows),
        "interrupted_calls":sum(r.status=="interrupted" for r in rows),
        "inconsistent_usage_calls":sum(consistent(r) is False for r in rows),
        "coverage":"no_calls_recorded" if not rows else "partial" if any(counts[k] for k in ("input_tokens","output_tokens","total_tokens")) else "reported",
        "billing_complete":False}}
