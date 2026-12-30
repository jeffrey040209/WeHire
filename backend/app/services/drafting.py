"""Staff-reviewed drafting, frozen inputs and fenced background completion."""
import json
from app.services import ai_models
from app.agents import vacancy_drafting, interview_drafting
from app.agents.drafting_common import validate as validate_proposal
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import drafting as store, jobs as job_store, vacancies as vacancy_store, library as library_store
from app.schemas.scorecard import GenerationRequest
from app.schemas.drafting import DraftSnapshot, DraftResult, VacancyProposal, InterviewProposal, interview_levels, per_level_count
from app.schemas.vacancy import UpdateRoleBriefInput
from app.services import jobs, vacancies, vacancy_context, application_context, recruitment_pipeline, audit, scorecards
from app.services.document_processing import ProcessingError
from app.workers import handlers


def source(db, user_id, vacancy_id, config_id, kind, *, lock=False, application_id=None):
    vacancy = vacancies.scoped(db, vacancy_id, user_id, lock=lock)
    vacancies.editable(vacancy)
    config = vacancies.get_version(db, vacancy, config_id)
    if kind == "interview":
        if config.status != "approved":
            raise jobs.JobError(409, "Interview questions require an approved configuration")
        if application_id:
            application = job_store.application(db, application_id, vacancy_id)
            if application is None:
                raise jobs.JobError(404, "Application not found")
            pinned = application_context.pinned(db, application)
            if pinned is None or pinned.id != config.id:
                raise jobs.JobError(409, "Use this application's pinned approved configuration")
    return vacancy, config


def visible(db, job, user_id):
    # Knowledge Base files are shared with everyone on the vacancy, and so are drafts built from them. Drafts
    # from the retired private document picks stay private to the person who picked them.
    frozen = job.payload.get("context") or {}
    return job.payload.get("kind") != "vacancy" or not frozen.get("sources") or frozen.get("shared") or job.requested_by_id == user_id


def lock_sources(db, job):
    """Vacancy lock precedes document locks; hold source stability through apply/completion."""
    frozen = job.payload.get("context") or {}
    for identifier in sorted({s["document_id"] for s in frozen.get("sources", [])}):
        if frozen.get("shared"):
            library_store.locked(db, identifier)
        else:
            library_store.document(db, identifier, job.requested_by_id, lock=True)


def current(db, job):
    snapshot = DraftSnapshot.model_validate(job.payload)
    try:
        _, config = source(db, job.requested_by_id, job.vacancy_id, snapshot.configuration_id,
            snapshot.kind, application_id=job.application_id)
        if config.revision != snapshot.source_revision:
            return False
        if snapshot.context and vacancy_context.problems(db, snapshot.context, config, job.requested_by_id):
            return False
        return True
    except (jobs.JobError, vacancies.VacancyError, vacancy_context.ContextError, application_context.ContextError):
        return False


def view(db, auth, job):
    if not visible(db, job, auth.user.id):
        raise jobs.JobError(404, "Draft not found")
    data = jobs.status(db, auth, job.id)
    receipt = store.receipt(db, job.id)
    question_set = store.question_set(db, job.id)
    data["inputs"] = {**{key: job.payload[key] for key in ("short_brief", "facts", "question_count")},
        "then_scorecard": bool(job.payload.get("then_scorecard"))}
    data.update(stale=not current(db, job), applied_revision=receipt.applied_revision if receipt else None,
        saved=bool(question_set and question_set.saved_by),
        saved_at=display_datetime(question_set.saved_at) if question_set else None)
    # The role-brief wording this proposal fills in; staff review it in the form and save it themselves.
    result = job_store.result(db, job.id) if job.payload.get("kind") == "vacancy" and job.status == "succeeded" else None
    data["rendered"] = proposal_fields(job, result) if result else None
    return data


def proposal_fields(job, result):
    snapshot = DraftSnapshot.model_validate(job.payload)
    proposal = VacancyProposal.model_validate(DraftResult.model_validate(result.data).proposal)
    return {"title": proposal.title, "jd": render_vacancy(proposal, snapshot),
        "responsibilities": "\n".join(f"• {x}" for x in proposal.responsibilities)}


def record(db, auth, vacancy_id, config_id, kind, job_id, *, lock=False):
    job = job_store.get(db, job_id)
    if job is None or job.task_type not in (f"{kind}.generate", f"{kind}.revise") or job.vacancy_id != vacancy_id or job.payload.get("configuration_id") != config_id:
        raise jobs.JobError(404, "Draft job not found")
    vacancy, config = source(db, auth.user.id, vacancy_id, config_id, kind, lock=lock, application_id=job.application_id)
    if not visible(db, job, auth.user.id):
        raise jobs.JobError(404, "Draft not found")
    return vacancy, config, job


BASICS = (("title", "role title"), ("seniority", "levels"), ("employment_type", "employment type"), ("location", "location"))


def missing_basics(brief):
    """Role basics a form-driven vacancy draft needs; level ranges are already checked by RoleBriefInput."""
    return [label for field, label in BASICS if not str(getattr(brief, field) or "").strip()]


def enqueue(db, auth, vacancy_id, config_id, kind, request, key, *, commit=True):
    vacancy, config = source(db, auth.user.id, vacancy_id, config_id, kind, lock=True, application_id=request.application_id)
    # Optional fields are left out at their defaults, so request keys sent before they existed still match.
    omit = ({"brief"} if request.brief is None else set()) | (set() if request.then_scorecard else {"then_scorecard"})
    fingerprint = jobs.digest(json.dumps({"kind": kind, "config_id": config_id, **request.model_dump(exclude=omit)}, sort_keys=True))
    prior = job_store.by_key(db, auth.user.id, vacancy_id, jobs.digest(key))
    if prior:
        if prior.deleted_at or prior.payload_hash != fingerprint or prior.task_type not in (f"{kind}.generate", f"{kind}.revise"):
            raise jobs.JobError(409, "Request key belongs to different work")
        return view(db, auth, prior)
    if kind == "vacancy":
        vacancies.ensure_draft(config, request.revision)
        if request.application_id:
            raise jobs.JobError(422, "Vacancy drafting does not accept an application")
        if not request.short_brief.strip():
            raise jobs.JobError(422, "Provide a short role brief")
        if request.brief is not None and (missing := missing_basics(request.brief)):
            # The role form drafts from its basics, so the description matches the levels and years.
            raise jobs.JobError(422, f"Fill in {', '.join(missing)} before drafting")
        if commit: recruitment_pipeline.guard_manual(db, config.id, stage="vacancy_draft")
        frozen = vacancy_context.snapshot(db, vacancy, config, auth.user.id)
    else:
        if request.brief is not None:
            raise jobs.JobError(422, "Interview drafting uses the approved role only")
        if request.then_scorecard:
            raise jobs.JobError(422, "Only a description draft can regenerate the scorecard")
        if commit and request.application_id is None: recruitment_pipeline.guard_manual(db, config.id, stage="interview")
        if config.revision != request.revision:
            raise jobs.JobError(409, "Configuration changed; reload")
        frozen = None
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        raise jobs.JobError(503, "Configure the LLM provider (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL)")
    previous = None
    if request.parent_job_id:
        _, _, parent = record(db, auth, vacancy_id, config_id, kind, request.parent_job_id)
        result = job_store.result(db, parent.id)
        receipt = store.receipt(db, parent.id)
        fresh = current(db, parent) or bool(receipt and receipt.applied_revision == config.revision)
        # An applied vacancy proposal that staff edited afterwards stays revisable: the revision then
        # works from their saved role details (always in the snapshot) rather than the outdated proposal.
        if parent.status != "succeeded" or result is None or not (fresh or kind == "vacancy" and receipt):
            raise jobs.JobError(409, "Parent draft is unavailable or stale")
        if parent.application_id != request.application_id:
            raise jobs.JobError(409, "Revision must retain its application scope")
        previous = DraftResult.model_validate(result.data).proposal if fresh else None
    # A revision of a draft that regenerates the scorecard keeps doing so.
    then_scorecard = request.then_scorecard or bool(request.parent_job_id and parent.payload.get("then_scorecard"))
    criteria = [{"criterion_id": c.id, "name": c.name, "description": c.description, "weight": str(c.weight), "level": c.level,
        "anchors": [{"rating": a.rating, "description": a.description} for a in vacancy_store.anchors(db, c.id)]}
        for c in vacancy_store.criteria(db, config.id)] if kind == "interview" else []
    # A multi-level vacancy's question_count is per level, lowered so every level fits in one call.
    question_count = per_level_count(request.question_count, interview_levels(c["level"] for c in criteria))
    snapshot = DraftSnapshot(kind=kind, configuration_id=config.id, source_revision=config.revision,
        brief=request.brief if request.brief is not None else {k: getattr(config, k) for k in vacancies.BRIEF_FIELDS}, short_brief=request.short_brief,
        facts=request.facts, criteria=criteria, question_count=question_count, context=frozen, then_scorecard=then_scorecard,
        model=settings.llm_model, base_url=settings.llm_base_url,
         timeout_seconds=settings.scorecard_timeout_seconds,
        temperature=settings.llm_temperature, max_tokens=settings.llm_max_tokens,
        parent_job_id=request.parent_job_id, instruction=request.instruction, previous_proposal=previous)
    job, created = job_store.insert_once(db, {"requested_by_id": auth.user.id, "vacancy_id": vacancy_id,
        "application_id": request.application_id, "task_type": f"{kind}.revise" if request.parent_job_id else f"{kind}.generate",
        "payload": snapshot.model_dump(mode="json"), "payload_hash": fingerprint, "idempotency_hash": jobs.digest(key),
        "status": "queued", "attempts": 0, "max_attempts": settings.job_max_attempts, "available_at": job_store.clock(db)})
    if not created:
        raise jobs.JobError(409, "Concurrent generation request; retry the original key")
    audit.job_event(db, job, "job.enqueued")
    if commit: recruitment_pipeline.on_auxiliary(db, job)
    (db.commit() if commit else db.flush())
    return view(db, auth, job)


def process(context, snapshot):
    recorder = getattr(context, "llm_recorder", None)
    if recorder is None:
        raise ProcessingError("draft_inputs_changed")
    with context.data_sessions() as db:
        job = job_store.get(db, recorder.lease.job_id)
        if not current(db, job):
            raise ProcessingError("draft_inputs_changed")
        passages = []
        if snapshot.context and snapshot.context.sources:
            config = vacancy_store.configuration(db, job.vacancy_id, snapshot.configuration_id)
            try:
                # Retrieval closes transactions around model calls; records remain references only.
                frozen = snapshot.context.model_copy(update={"query": (snapshot.short_brief + "\n" + snapshot.context.query)[:4000]})
                passages = vacancy_context.retrieve(db, frozen, config, job.requested_by_id, context=context)["items"]
            except vacancy_context.ContextError as error:
                if error.status >= 500:
                    raise handlers.TransientTaskError() from None
                raise ProcessingError("draft_inputs_changed") from None
    context.check()
    if snapshot.kind == "vacancy":
        return vacancy_drafting.draft(context, snapshot, passages=passages)
    return interview_drafting.draft(context, snapshot)


def finish(db, job, raw):
    snapshot = DraftSnapshot.model_validate(job.payload)
    result = DraftResult.model_validate(raw)
    if any(getattr(result, k) != getattr(snapshot, k) for k in ("kind", "configuration_id", "source_revision", "provider", "model")):
        raise ValueError("Draft provenance mismatch")
    schema = VacancyProposal if snapshot.kind == "vacancy" else InterviewProposal
    proposal = schema.model_validate(result.proposal)
    passages = []
    if snapshot.context:
        for source_ref in snapshot.context.sources:
            index = library_store.index_for_job(db, source_ref.index_job_id)
            if index is None or index.version_id != source_ref.version_id:
                raise ValueError("Frozen index unavailable")
            passages.extend({"chunk_id": c.id, "text": c.text, "document_id": source_ref.document_id,
                "version_id": source_ref.version_id, "location": c.location, "page": c.page}
                for c in library_store.source_chunks(db, index.id))
        allowed = {c["chunk_id"]: c for c in passages}
        if any(r.get("chunk_id") not in allowed or any(r.get(key) != allowed[r["chunk_id"]][key]
                for key in ("document_id", "version_id", "location", "page")) for r in result.source_references):
            raise ValueError("Invalid source provenance")
    elif result.source_references:
        raise ValueError("Unexpected source provenance")
    validate_proposal(proposal, snapshot, passages)
    result.proposal = proposal.model_dump()
    result.stale_at_completion = not current(db, job)
    if snapshot.kind == "interview" and store.question_set(db, job.id) is None:
        store.create_set(db, job_id=job.id, configuration_id=snapshot.configuration_id,
            application_id=job.application_id, data=result.proposal)
    audit.record(db, "draft.proposal_saved", actor_id=job.requested_by_id, vacancy_id=job.vacancy_id,
        configuration_id=snapshot.configuration_id, application_id=job.application_id, job_id=job.id)
    return result.model_dump(mode="json")


def render_vacancy(proposal, snapshot):
    # Consolidate historical skill tags without rewriting saved proposals or source provenance.
    seen = {item.casefold() for item in proposal.project_tech_stack}
    common = []
    for item in [*proposal.common_tech_stack, *proposal.skill_tags]:
        if item.casefold() not in seen:
            common.append(item)
            seen.add(item.casefold())
    sections = [("About the Role", proposal.about_role),
        ("Requirements", "\n".join(f"• {x}" for x in proposal.essential_requirements)),
        ("Nice to Have", "\n".join(f"• {x}" for x in proposal.desirable_requirements)),
        ("Tech Stack", "\n".join(f"{name}: {', '.join(items)}" for name, items in (
            ("Project stack", proposal.project_tech_stack), ("Common for this role", common)) if items))]
    # Legacy jobs may carry employer facts; new requests leave them empty so these sections are omitted.
    facts = snapshot.facts
    details = [("Type", facts.contract_type), ("Work Mode", facts.work_mode), ("Working Days", facts.working_days)]
    sections += [("Employment Details", "\n".join(f"{name}: {value}" for name, value in details if value)),
        ("What You'll Gain", "\n".join(f"• {x}" for x in facts.benefits)), ("Company Information", facts.company_information)]
    return "\n\n".join(f"{name}\n{text}" for name, text in sections if text)


def apply(db, auth, vacancy_id, config_id, job_id, request):
    vacancy, config, job = record(db, auth, vacancy_id, config_id, "vacancy", job_id, lock=True)
    lock_sources(db, job)
    receipt = store.receipt(db, job.id)
    if receipt and receipt.applied_revision == config.revision:
        return vacancies.vacancy_view(db, vacancy)
    vacancies.ensure_draft(config, request.revision)
    result = job_store.result(db, job.id)
    staff_brief = getattr(request, "brief", None)
    if staff_brief is not None and job.status == "succeeded" and result is not None and not receipt and not current(db, job):
        # The proposal went stale after staff placed it in the form (e.g. its source documents changed).
        # The reviewed form is still theirs to keep: save it as an ordinary role-brief save, without
        # recording the stale proposal as applied.
        return vacancies.save_brief(db, vacancy, config, UpdateRoleBriefInput(**staff_brief.model_dump(), revision=config.revision), actor_id=auth.user.id)
    if not current(db, job) or job.status != "succeeded" or result is None or receipt:
        raise jobs.JobError(409, "Draft is unavailable, stale or already applied")
    snapshot = DraftSnapshot.model_validate(job.payload)
    if staff_brief is not None:
        # Staff placed the proposal into the role-brief form, reviewed (and possibly edited) it, then saved:
        # the form is authoritative, including its title, description and responsibilities.
        values = staff_brief.model_dump()
    else:
        # Older callers omit brief and keep the original behaviour: snapshot settings plus the AI prose.
        fields = proposal_fields(job, result)
        if len(fields["jd"]) > 20000 or len(fields["responsibilities"]) > 20000:
            raise jobs.JobError(422, "Draft exceeds vacancy field limits; request a shorter revision")
        values = {**snapshot.brief.model_dump(), **fields}
    # Seniority, location, employment type and work mode belong to staff.
    # Ignore legacy model role_details even when a staff field is blank.
    # Advertised salary is edited by staff or applied through the researched salary workflow.
    # Same rule as saving the role brief: every required field must be filled before anything is saved.
    missing = vacancies.brief_errors(values)
    if missing:
        raise jobs.JobError(422, "; ".join(missing) + " before saving the role brief")
    vacancy_store.save_brief(db, vacancy, config, vacancies.with_levels(values), invalidate_scorecard=True)
    store.create_receipt(db, job_id=job.id, configuration_id=config.id,
        applied_revision=config.revision, applied_by=auth.user.id)
    audit.record(db, "draft.applied", actor_id=auth.user.id, vacancy_id=vacancy.id, configuration_id=config.id, job_id=job.id)
    recruitment_pipeline.on_reviewed_stage(db, job, "vacancy_draft", auth.user.id)
    follow_up = scorecard_after(db, auth, vacancy.id, config, job) if snapshot.then_scorecard else None
    db.commit()
    view = vacancies.vacancy_view(db, vacancy)
    return {**view, "scorecard_follow_up": follow_up} if follow_up else view


def scorecard_after(db, auth, vacancy_id, config, job):
    """Regenerate the scorecard from the description staff just saved, as if they had clicked Regenerate.

    Runs in a savepoint: when it can't start (no model configured, preparation owns the scorecard step) the
    saved role brief is kept and staff are told to regenerate it themselves. The scorecard is a proposal
    that staff still review and apply."""
    if scorecards.store.active(db, vacancy_id, config.id):
        return {"status": "started"}  # already on its way, e.g. queued by a preparation plan
    try:
        with db.begin_nested():
            recruitment_pipeline.guard_manual(db, config.id, stage="scorecard")
            started = scorecards.enqueue(db, auth, vacancy_id, config.id, GenerationRequest(revision=config.revision),
                f"kb-update-scorecard-{job.id}", commit=False)
            recruitment_pipeline.on_manual(db, job_store.get(db, started["id"]))
        return {"status": "started", "job_id": started["id"]}
    except (jobs.JobError, vacancies.VacancyError, vacancy_context.ContextError) as error:
        return {"status": "failed", "detail": error.detail}


def _interview_inputs(db, config):
    """What interview drafting reads from a version: the role form and the criteria (ids aside)."""
    return ({key: getattr(config, key) for key in vacancies.BRIEF_FIELDS},
        [(c.name, c.description, str(c.weight), c.level, [(a.rating, a.description) for a in vacancy_store.anchors(db, c.id)])
         for c in vacancy_store.criteria(db, config.id)])


def copy_interviews(db, vacancy, source, target, actor_id):
    """Put the source version's saved interview questions on a just-approved version with the same role
    form and criteria (a vacancy switched to external), so they are not drafted again.

    Returns the new interview job id, or None when there is nothing safe to copy; the usual drafting
    then runs. The copy is its own succeeded job and saved question set; the source stays untouched.
    """
    if source is None or source.status != "approved" or target.status != "approved":
        return None
    if _interview_inputs(db, source) != _interview_inputs(db, target):
        return None
    saved = next((row for row in store.sets_for(db, source.id) if row.saved_by and row.application_id is None), None)
    original = job_store.get(db, saved.job_id) if saved else None
    result = job_store.result(db, saved.job_id) if saved else None
    if original is None or result is None or original.status != "succeeded":
        return None
    # Criteria are copied in order with new ids; questions point at the new ones.
    ids = {old.id: new.id for old, new in zip(vacancy_store.criteria(db, source.id), vacancy_store.criteria(db, target.id))}
    criteria = [{"criterion_id": c.id, "name": c.name, "description": c.description, "weight": str(c.weight), "level": c.level,
        "anchors": [{"rating": a.rating, "description": a.description} for a in vacancy_store.anchors(db, c.id)]}
        for c in vacancy_store.criteria(db, target.id)]
    try:
        snapshot = DraftSnapshot.model_validate({**original.payload, "configuration_id": target.id,
            "source_revision": target.revision, "brief": {key: getattr(target, key) for key in vacancies.BRIEF_FIELDS},
            "criteria": criteria, "parent_job_id": None, "instruction": "", "previous_proposal": None})
        proposal = json.loads(json.dumps(saved.data))
        for question in proposal.get("questions") or []:
            question["criterion_ids"] = [ids[i] for i in question.get("criterion_ids") or [] if i in ids]
        validate_proposal(InterviewProposal.model_validate(proposal), snapshot, [])
        data = DraftResult.model_validate({**result.data, "configuration_id": target.id,
            "source_revision": target.revision, "proposal": proposal, "stale_at_completion": False}).model_dump(mode="json")
    except ValueError:
        return None
    clock = job_store.clock(db)
    job, created = job_store.insert_once(db, {"requested_by_id": actor_id, "vacancy_id": vacancy.id, "application_id": None,
        "task_type": "interview.generate", "payload": snapshot.model_dump(mode="json"),
        "payload_hash": jobs.digest(json.dumps({"kind": "interview", "config_id": target.id, "copied_from_job_id": original.id}, sort_keys=True)),
        "idempotency_hash": jobs.digest(f"interview-copy:{target.id}:{original.id}"), "status": "succeeded", "attempts": 0,
        "max_attempts": get_settings().job_max_attempts, "available_at": clock, "started_at": clock, "completed_at": clock})
    if not created:
        return job.id
    job_store.add_result(db, job.id, data)
    row = store.create_set(db, job_id=job.id, configuration_id=target.id, application_id=None, data=proposal)
    # Reviewed once already: keep who saved the originals.
    store.save_set(row, saved.saved_by, clock)
    audit.record(db, "interview.copied", actor_id=actor_id, vacancy_id=vacancy.id, configuration_id=target.id, job_id=job.id)
    return job.id


def save_interviews(db, auth, vacancy_id, config_id, job_id, request):
    _, config, job = record(db, auth, vacancy_id, config_id, "interview", job_id, lock=True)
    row = store.question_set(db, job.id)
    if config.revision != request.revision or not current(db, job) or job.status != "succeeded" or row is None:
        raise jobs.JobError(409, "Question set is unavailable or stale")
    if row.saved_by is None:
        store.save_set(row, auth.user.id, job_store.clock(db))
        audit.record(db, "interview.saved", actor_id=auth.user.id, vacancy_id=vacancy_id,
            configuration_id=config_id, application_id=job.application_id, job_id=job.id)
        recruitment_pipeline.on_reviewed_stage(db, job, "interview", auth.user.id)
        db.commit()
    return view(db, auth, job)


def unsaved(db, auth, vacancy_id, config_id):
    """AI drafts of this version that finished but were never saved, so approving can warn that they would be
    left out: {"description": job id or None, "scorecard": job id or None}."""
    vacancy = vacancies.scoped(db, vacancy_id, auth.user.id)
    config = vacancies.get_version(db, vacancy, config_id)
    return {part: job.id if job is not None and visible(db, job, auth.user.id) else None
            for part, job in vacancy_context.pending(db, config).items()}


def prepare(db, auth, vacancy_id, config_id, request):
    vacancy, config = source(db, auth.user.id, vacancy_id, config_id, "vacancy", lock=True)
    vacancies.ensure_draft(config, request.revision)
    errors = vacancies.brief_errors(vacancies.content(db, config))
    if errors:
        raise jobs.JobError(422, "; ".join(errors))
    recruitment_pipeline.guard_manual(db, config.id, stage="scorecard")
    if not recruitment_pipeline.enabled():
        raise jobs.JobError(409, "Recruitment automation is disabled; use the existing Scorecard controls")
    recruitment_pipeline.on_brief(db, vacancy, config, auth.user.id)
    db.commit()
    return vacancies.vacancy_view(db, vacancy)
