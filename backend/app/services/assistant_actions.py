"""Assistant action cards: the model proposes from scoped reads; only the owner's confirmation executes.

Proposals run inside the worker's read-only transaction and never write. Confirmation reuses the
same domain services as the staff UI (permissions, idempotency, pipeline hooks and audit), keyed
deterministically per card so a double click or retry cannot act twice.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlparse
from pydantic import ValidationError
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.schemas.profile import full_name
from app.crud import (
    assistant as store,
    documents as document_store,
    evidence as evidence_store,
    jobs as job_store,
    vacancies as vacancy_store,
)
from app.schemas.assistant import (
    ActionProposal,
    DecisionEdits,
    InterviewEdits,
    NoEdits,
    RevisionEdits,
    SalaryEdits,
)
from app.schemas.drafting import DraftRequest
from app.schemas.matching import MatchingRequest
from app.schemas.review import DecisionRequest, RecommendationRequest
from app.schemas.salary import MarketRole, ResearchRequest
from app.services import (
    application_context,
    assistant_reads,
    audit,
    dashboard,
    discovery,
    documents,
    drafting,
    eligibility,
    jobs,
    matching,
    review,
    salary,
    vacancies,
    vacancy_context,
)

EXPIRY = timedelta(hours=24)
MAX_PER_MESSAGE = 5
def domain_errors():
    """Resolved at call time: jobs imports this module indirectly, so its classes may not exist yet at import."""
    return (
        jobs.JobError,
        documents.DocumentError,
        vacancies.VacancyError,
        eligibility.EligibilityError,
        vacancy_context.ContextError,
        application_context.ContextError,
    )
EDITS = {
    "record_decision": DecisionEdits,
    "reassess_matching": NoEdits,
    "draft_interview_questions": InterviewEdits,
    "revise_vacancy_draft": RevisionEdits,
    "start_salary_research": SalaryEdits,
    "find_potential_candidates": NoEdits,
}
CATEGORY = {
    "priority_review": "Priority review",
    "standard_review": "Standard review",
    "lower_match": "Lower match",
    "requirement_check": "Requirement check",
    "processing_issue": "Processing issue",
}
OUTCOME = {"shortlist": "Shortlisted", "hold": "On hold", "reject": "Rejected"}
MANDATORY = {"met": "Met", "not_met": "Not met", "unknown": "Unknown"}
ACTIVE = {"queued", "running"}


class Unavailable(Exception):
    """A server-authored reason the card cannot be prepared; safe to show the model and staff."""


def unavailable(reason):
    raise Unavailable(reason)


def require_model():
    if not configured(get_settings()):
        unavailable("The AI model is not configured on the server, so this action cannot run.")


def detail(label, value):
    return {"label": label, "value": str(value)[:300]}


def application_scope(db, user_id, application_id):
    app = documents.owned(db, application_id, user_id, staff=True)
    vacancy = dashboard.vacancy(db, user_id, app.vacancy_id)
    if vacancy.status == "archived":
        unavailable("This vacancy is archived and read-only.")
    candidate = job_store.user(db, app.candidate_user_id)
    return app, vacancy, (full_name(candidate) or candidate.email) if candidate else (app.external_name or f"Application {app.id}")


def vacancy_scope(db, user_id, vacancy_id):
    vacancy = dashboard.vacancy(db, user_id, vacancy_id)
    if vacancy.status == "archived":
        unavailable("This vacancy is archived and read-only.")
    return vacancy


def resumes_url(vacancy_id, application_id):
    return assistant_reads.application_url(vacancy_id, application_id)


def vacancy_url(vacancy_id, version_id=None, tab=None, section=None):
    """Vacancy studio deep link: the version, tab and panel where the card's result appears."""
    query = [f"id={vacancy_id}"] + [f"{key}={value}" for key, value in
        (("version", version_id), ("tab", tab), ("section", section)) if value]
    return "/staff/vacancies?" + "&".join(query)


def application_facts(app, vacancy, email, view):
    calculation = view["calculation"] or {}
    points = calculation.get("final_total") or calculation.get("earned_points")
    latest = view["decisions"][0] if view["decisions"] else None
    return [
        detail("Candidate", email),
        detail("Vacancy", vacancy.title),
        detail("Rubric points", f"{points} / 100" if points else "Not scored yet"),
        detail("AI review", CATEGORY.get(view["category"], "Not generated")),
        detail("Mandatory requirements", MANDATORY.get(view["eligibility"]["current"]["state"], "Unknown")),
        detail("Current decision", OUTCOME[latest["outcome"]] if latest else "Not reviewed"),
    ]


# ---- Proposals (read-only) ---------------------------------------------------------------------

def propose_decision(db, user_id, args):
    app, vacancy, email = application_scope(db, user_id, args.application_id)
    view = review.view(db, SimpleNamespace(user=job_store.user(db, user_id)), app.id)
    current = view["recommendation"]
    recommendation_id = current["id"] if current and not view["outdated"] else None
    if recommendation_id is None and not view["technical_issue"]:
        unavailable("There is no current AI recommendation to decide against. Offer reassess_matching "
            "with scope=recommendation, or ask staff to review the application in the review page.")
    return {
        "title": "Record decision",
        "subject": f"Application {app.id} · {vacancy.title}",
        "details": application_facts(app, vacancy, email, view),
        "note": "Saves a staff decision in this application's history. A later decision supersedes it; "
            "earlier ones stay visible.",
        "params": {"review_context": view["review_context"], "recommendation_id": recommendation_id},
        "defaults": {"outcome": args.outcome, "remark": args.remark},
        "url": resumes_url(vacancy.id, app.id),
    }, {"preselected_outcome": args.outcome, "current_review": CATEGORY.get(view["category"])}


def propose_reassessment(db, user_id, args):
    require_model()
    app, vacancy, email = application_scope(db, user_id, args.application_id)
    if not documents.context(db, app)[2]:
        unavailable("Screening needs an active approved vacancy configuration.")
    versions = document_store.versions(db, app.id)
    if not versions:
        unavailable("This application has no resume to assess.")
    latest = versions[0]
    view = review.view(db, SimpleNamespace(user=job_store.user(db, user_id)), app.id)
    if args.scope == "matching":
        runs = evidence_store.runs(db, latest.id)
        extraction_job = job_store.get(db, runs[0].job_id) if runs else None
        if extraction_job is None or extraction_job.status != "succeeded":
            unavailable("Evidence extraction for the latest resume has not completed. Staff can rerun it in the resume workspace.")
        if any(job.status in ACTIVE for job in matching.store.recent_jobs(db, app.id, latest.id)):
            unavailable("Matching is already running for this application.")
        params = {"document_id": latest.id, "extraction_id": runs[0].id}
        note = ("Re-scores the latest resume against the pinned scorecard with AI. Earlier results stay "
            "in history; the review category is refreshed afterwards.")
    else:
        results = matching.store.results(db, app.id, latest.id)
        if not results:
            unavailable("There is no matching result to recommend from. Offer scope=matching instead.")
        if any(job.status in ACTIVE for job in review.store.recent_jobs(db, app.id)):
            unavailable("A recommendation is already being generated for this application.")
        params = {"screening_result_id": results[0].id}
        note = "Regenerates the AI review category from the current matching result. Earlier recommendations stay in history."
    return {
        "title": "Reassess matching" if args.scope == "matching" else "Refresh recommendation",
        "subject": f"Application {app.id} · {vacancy.title}",
        "details": [*application_facts(app, vacancy, email, view)[:4], detail("Resume", f"Version {latest.version}")],
        "note": note, "params": {**params, "scope": args.scope}, "defaults": {},
        "url": resumes_url(vacancy.id, app.id),
    }, {"scope": args.scope}


def propose_interview(db, user_id, args):
    require_model()
    app, vacancy, email = application_scope(db, user_id, args.application_id)
    config = application_context.pinned(db, app)
    if config is None or config.status != "approved":
        unavailable("This application has no pinned approved configuration for interview questions.")
    drafting.source(db, user_id, vacancy.id, config.id, "interview", application_id=app.id)
    history = [job for job in drafting.store.recent(db, vacancy.id, config.id, "interview") if job.application_id == app.id]
    if any(job.status in ACTIVE for job in history):
        unavailable("Interview questions are already being generated for this application.")
    parent = next((job for job in history if job.status == "succeeded" and drafting.current(db, job)), None)
    if args.instruction and parent is None:
        unavailable("There is no earlier question set for this application to revise. Offer a first set without an instruction.")
    return {
        "title": "Draft interview questions",
        "subject": f"Application {app.id} · {vacancy.title}",
        "details": [detail("Candidate", email), detail("Vacancy", vacancy.title),
            detail("Approved version", f"Version {config.version}"),
            detail("Basis", "Revise the latest question set" if args.instruction else "Approved role and scorecard")],
        "note": "Generates role-based questions with AI from the approved scorecard; no candidate personal data is "
            "used. Review and save them in the vacancy's Interview tab.",
        "params": {"configuration_id": config.id, "revision": config.revision, "parent_job_id": parent.id if parent else None},
        "defaults": {"question_count": args.question_count, "instruction": args.instruction},
        "url": vacancy_url(vacancy.id, config.id, "interview", "interview-drafting"),
    }, {"revises_existing_set": bool(args.instruction)}


def propose_revision(db, user_id, args):
    require_model()
    vacancy = vacancy_scope(db, user_id, args.vacancy_id)
    draft = next((c for c in vacancy_store.configurations(db, vacancy.id) if c.status == "draft"), None)
    if draft is None:
        unavailable("This vacancy has no unapproved draft. Approved versions cannot change; staff can create "
            "a new draft version in the vacancy studio first.")
    history = drafting.store.recent(db, vacancy.id, draft.id, "vacancy")
    if any(job.status in ACTIVE for job in history):
        unavailable("A vacancy draft is already being generated.")
    usable = [job for job in history if job.status == "succeeded" and drafting.visible(db, job, user_id)]
    receipts = {job.id: drafting.store.receipt(db, job.id) for job in usable}
    parent = next((job for job in usable if drafting.current(db, job)
        or receipts[job.id] and receipts[job.id].applied_revision == draft.revision), None)
    # Staff edited the role brief after applying the AI draft: revise their saved wording instead.
    edited = parent is None and (parent := next((job for job in usable if receipts[job.id]), None)) is not None
    if parent is None:
        unavailable("This draft has no AI-generated role brief yet (or its AI draft was never applied). Staff can "
            "generate and apply the first AI draft in the vacancy studio, then ask again.")
    return {
        "title": "Revise vacancy draft",
        "subject": f"{draft.title or vacancy.title} · Draft version {draft.version}",
        "details": [detail("Vacancy", vacancy.title), detail("Draft", f"Version {draft.version} (not approved)"),
            detail("Revises", "Saved role brief (edited after the AI draft)" if edited
                else f"AI draft from {display_datetime(parent.created_at)}")],
        "note": "Creates a revised AI proposal. Nothing on the vacancy changes until you review and apply it in the vacancy studio.",
        "params": {"configuration_id": draft.id, "revision": draft.revision, "parent_job_id": parent.id,
            "short_brief": parent.payload.get("short_brief", "")},
        "defaults": {"instruction": args.instruction},
        "url": vacancy_url(vacancy.id, draft.id, "brief", "vacancy-drafting"),
    }, {"draft_version": draft.version}


MARKET_LABELS = {"full_time": "Full time", "part_time": "Part time", "contract": "Contract",
    "internship": "Internship", "temporary": "Temporary"}


def propose_market_salary(db, user_id, args):
    """A role title staff named that is not one of their vacancies: public research, nothing to apply."""
    settings = get_settings()
    if not settings.tavily_api_key or not settings.tavily_api_key.get_secret_value() or not configured(settings):
        unavailable("Salary research is not configured on the server (web search and AI model).")
    if salary.store.active_market(db, user_id):
        unavailable("A market salary search is already running; wait for it to finish.")
    role = MarketRole(title=" ".join(args.role_title.split()), seniority=args.seniority,
        location=" ".join((args.location or "Malaysia").split()), employment_type=args.employment_type or "full_time")
    low = args.experience_min if args.experience_min is not None else 0
    high = args.experience_max if args.experience_max is not None else min(60, low + 2)
    if low > high:
        unavailable("The experience range is reversed; ask staff for the intended range.")
    title = f"{role.seniority.capitalize()} {role.title}" if role.seniority and role.seniority not in role.title.lower() else role.title
    return {
        "title": "Start market salary research",
        "subject": f"{title} · {role.location}",
        "details": [detail("Role", title), detail("Location", role.location),
            detail("Employment", MARKET_LABELS[role.employment_type])],
        "note": "Searches public salary sources on the web, then AI estimates a range for this role. It is not "
            "linked to a vacancy, so the result is shown here for reference and nothing is saved to a vacancy.",
        "params": {"role": role.model_dump(mode="json")},
        "defaults": {"experience_min": low, "experience_max": high, "currency": args.currency or "MYR",
            "period": args.period or "month"},
        "url": None,
    }, {"experience_years": f"{low}-{high}", "mode": "market research for a role title, not linked to a vacancy"}


def propose_salary(db, user_id, args):
    if args.vacancy_id is None:
        return propose_market_salary(db, user_id, args)
    vacancy = vacancy_scope(db, user_id, args.vacancy_id)
    config = next((c for c in vacancy_store.configurations(db, vacancy.id) if c.status in {"draft", "approved"}), None)
    if config is None:
        unavailable("This vacancy has no live configuration to research.")
    settings = get_settings()
    if not settings.tavily_api_key or not settings.tavily_api_key.get_secret_value() or not configured(settings):
        unavailable("Salary research is not configured on the server (web search and AI model).")
    if not all([config.title, config.seniority, config.location, config.employment_type]):
        unavailable("Save the role's title, seniority, location and employment type in the vacancy studio first.")
    if any(job.status in ACTIVE for job in salary.store.recent(db, vacancy.id, config.id)):
        unavailable("Salary research is already running for this vacancy.")
    low = args.experience_min if args.experience_min is not None else (config.min_experience_years or 0)
    high = args.experience_max if args.experience_max is not None else min(60, low + 2)
    if low > high:
        unavailable("The experience range is reversed; ask staff for the intended range.")
    role = " · ".join(str(value) for value in [config.title, config.seniority, config.location, config.employment_type] if value)
    return {
        "title": "Start salary research",
        "subject": f"{config.title or vacancy.title} · Version {config.version}",
        "details": [detail("Vacancy", vacancy.title), detail("Role", role),
            detail("Version", f"Version {config.version} ({config.status})")],
        "note": "Searches public salary sources on the web, then AI estimates a range. Nothing changes on the "
            "vacancy unless you apply the result in the vacancy studio.",
        "params": {"configuration_id": config.id, "revision": config.revision},
        "defaults": {"experience_min": low, "experience_max": high,
            "currency": args.currency or config.salary_currency or "MYR", "period": args.period or "month"},
        "url": vacancy_url(vacancy.id, config.id, "brief", "salary-research"),
    }, {"experience_years": f"{low}-{high}"}


def propose_discovery(db, user_id, args):
    vacancy = vacancy_scope(db, user_id, args.vacancy_id)
    if not discovery.enabled():
        unavailable("Candidate discovery is disabled on the server.")
    require_model()
    config_id = discovery.store.latest_approved(db, vacancy.id)
    if config_id is None:
        unavailable("Potential candidates need an approved vacancy version.")
    config = discovery.target(db, user_id, vacancy.id, config_id)
    if discovery.store.active(db, config.id) is not None:
        unavailable("A potential-candidate search is already running for this vacancy.")
    return {
        "title": "Find potential candidates",
        "subject": f"{config.title or vacancy.title} · Version {config.version}",
        "details": [detail("Vacancy", vacancy.title), detail("Approved version", f"Version {config.version}"),
            detail("Searches", "Past applicants and uploaded resumes in your assigned vacancies")],
        "note": "Retrieves people with similar evidence and evaluates up to 5 with AI. Results appear on "
            "Candidates, matched to this vacancy; no one is contacted.",
        "params": {"configuration_id": config.id}, "defaults": {},
        "url": potential_url(vacancy.id),
    }, {}


PROPOSERS = {
    "record_decision": propose_decision,
    "reassess_matching": propose_reassessment,
    "draft_interview_questions": propose_interview,
    "revise_vacancy_draft": propose_revision,
    "start_salary_research": propose_salary,
    "find_potential_candidates": propose_discovery,
}


def propose(db, user_id, name, args):
    """Return (model_view, references, proposal). Raises Unavailable with a safe reason."""
    dashboard.staff(db, user_id)
    card, summary = PROPOSERS[name](db, user_id, args)
    application_id = getattr(args, "application_id", None)
    vacancy_id = getattr(args, "vacancy_id", None)
    if application_id:
        vacancy_id = documents.owned(db, application_id, user_id, staff=True).vacancy_id
    proposal = ActionProposal(tool=name, vacancy_id=vacancy_id, application_id=application_id, **card).model_dump(mode="json")
    refs = [assistant_reads.reference("application", application_id, vacancy_id, f"Application {application_id}") if application_id
        else assistant_reads.reference("vacancy", vacancy_id, vacancy_id, dashboard.vacancy(db, user_id, vacancy_id).title)] \
        if application_id or vacancy_id else []
    view = {"status": "awaiting_staff_confirmation", "card": proposal["title"], "subject": proposal["subject"],
        **{key: value for key, value in summary.items() if value is not None},
        "notice": "Nothing has been saved or started. A confirmation card is shown under your answer; "
            "staff can adjust it and must click Confirm."}
    return view, refs, proposal


def visible(db, user_id, proposal):
    try:
        if proposal["vacancy_id"] is None and not proposal["application_id"]:
            return proposal["tool"] == "start_salary_research"  # Market card: owner-only, no vacancy scope.
        if proposal["application_id"]:
            app = documents.owned(db, proposal["application_id"], user_id, staff=True)
            if app.vacancy_id != proposal["vacancy_id"]:
                return False
        dashboard.vacancy(db, user_id, proposal["vacancy_id"])
        return True
    except (*domain_errors(), KeyError, TypeError):
        return False


# ---- Persistence and client views ----------------------------------------------------------------

def save(db, user_id, conversation_id, message_id, proposals):
    for position, proposal in enumerate(proposals[:MAX_PER_MESSAGE]):
        store.add_action(db, conversation_id=conversation_id, message_id=message_id, owner_id=user_id,
            position=position, tool=proposal["tool"], vacancy_id=proposal["vacancy_id"],
            application_id=proposal["application_id"], proposal=proposal, status="proposed", result=None)


def expired(row):
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    return row.status == "proposed" and datetime.now(timezone.utc) - created > EXPIRY


def potential_url(vacancy_id):
    """Potential-candidate results show on the Candidates page, matched to the vacancy."""
    return f"/staff/candidates?match={vacancy_id}"


def link(row):
    # Cards saved before application links carried the ID still open on that application.
    if row.application_id and row.proposal["url"] == f"/staff/resumes?vacancy_id={row.vacancy_id}":
        return resumes_url(row.vacancy_id, row.application_id)
    if row.vacancy_id is None:
        return row.proposal.get("url")
    # Older potential-candidate cards opened the vacancy studio or the (removed) administration results tab.
    studio = vacancy_url(row.vacancy_id)
    url = row.proposal["url"]
    if row.tool == "find_potential_candidates" and (url == studio or url.startswith(studio + "&")
            or url == f"/admin/vacancies/{row.vacancy_id}?tab=potential"):
        return potential_url(row.vacancy_id)
    return row.proposal["url"]


def clip(text, limit=320):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def discovery_progress(db, row):
    """Potential-candidate search: run state, then the top evaluated candidates by score."""
    run_id = (row.result or {}).get("run_id")
    if not isinstance(run_id, int):
        return None
    try:
        view = discovery.detail(db, row.owner_id, row.vacancy_id, run_id)
    except domain_errors():
        return None
    status = {"ready": "succeeded"}.get(view["status"], view["status"])
    value = {"status": status, "failure_reason": view.get("failure_reason") if status == "failed" else None}
    if status == "succeeded":
        scored = [item for item in view["items"] if item["status"] == "succeeded" and item["data"]]
        value["candidates"] = {"evaluated": len(scored), "total": view["progress"]["total"],
            "counts": {key: sum(item["category"] == key for item in scored) for key in discovery.CATEGORY_LABELS},
            "top": [{"application_id": item["application_id"], "category": item["category"],
                "score": item["data"]["calculation"].get("final_total") or item["data"]["calculation"].get("earned_points")}
                for item in scored[:5]]}
    return value


def salary_evidence(data, calculation):
    """The public sources the range was computed from, each with the band it gave."""
    pages = {page.get("source_id"): page for page in data.get("sources") or [] if isinstance(page, dict)}
    rows = []
    for item in (calculation.get("included") or [])[:10]:
        page = pages.get(item.get("source_id")) or {}
        url = page.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")) or len(url) > 2000:
            continue
        rows.append({"title": clip(page.get("title") or urlparse(url).hostname, 160), "url": url,
            "site": clip((urlparse(url).hostname or "").removeprefix("www."), 80),
            "minimum": item.get("minimum"), "maximum": item.get("maximum")})
    return rows


def job_outcome(db, row, job):
    """A compact, display-ready summary of a finished job, per card type."""
    result = job_store.result(db, job.id)
    data = result.data if result else {}
    if row.tool == "start_salary_research":
        calculation, interpretation = data.get("calculation") or {}, data.get("interpretation") or {}
        # A rejected AI proposal keeps its evidence; its summary would quote the rejected range, so omit it.
        issue = calculation.get("proposal_issue")
        return {"salary": {key: calculation.get(key) for key in ("status", "minimum", "maximum", "currency", "period")} | {
            "sources": len(calculation.get("included") or []), "summary": None if issue else interpretation.get("summary"),
            "as_of": data.get("as_of"), "issue": issue, "required": calculation.get("required_sources"),
            "market": row.vacancy_id is None, "evidence": salary_evidence(data, calculation)}}
    if row.tool == "draft_interview_questions":
        questions = (data.get("proposal") or {}).get("questions") or []
        return {"questions": [{"question": clip(q.get("question"), 400), "topic": clip(q.get("topic"), 80)} for q in questions[:15]]}
    if row.tool == "revise_vacancy_draft":
        proposal = data.get("proposal") or {}
        return {"vacancy": {"title": clip(proposal.get("title"), 200), "about": clip(proposal.get("about_role"), 360),
            "responsibilities": [clip(item, 160) for item in (proposal.get("responsibilities") or [])[:3]],
            "requirements": [clip(item, 160) for item in (proposal.get("essential_requirements") or [])[:3]],
            "responsibility_count": len(proposal.get("responsibilities") or []),
            "requirement_count": len(proposal.get("essential_requirements") or [])}}
    if row.tool == "reassess_matching" and job.task_type == "resume.recommend":
        output = data.get("output") or {}
        return {"recommendation": {"category": output.get("category"), "rationale": clip(output.get("rationale"), 360),
            "strengths": len(output.get("strengths") or []), "gaps": len(output.get("gaps") or [])}}
    if row.tool == "reassess_matching":
        screening = matching.store.result(db, job.id)
        calculation = screening.calculation if screening else {}
        return {"matching": {"status": calculation.get("status"), "final_total": calculation.get("final_total"),
            "earned_points": calculation.get("earned_points"), "assessed_weight": calculation.get("assessed_weight"),
            "criteria": len(calculation.get("criteria") or [])}}
    return {}


def progress(db, row):
    """Live state of the work a confirmed card started, so the card can show its outcome."""
    if row.status != "confirmed":
        return None
    if row.tool == "find_potential_candidates":
        return discovery_progress(db, row)
    job_id = (row.result or {}).get("job_id")
    job = job_store.get(db, job_id) if isinstance(job_id, int) else None
    if job is None or job.vacancy_id != row.vacancy_id:
        return None
    value = {"status": job.status, "failure_reason": jobs.FAILURE_MESSAGES.get(job.failure_code) if job.status == "failed" else None}
    if job.status == "succeeded":
        value |= job_outcome(db, row, job)
    return value


def describe(row, live=None):
    proposal = row.proposal
    return {
        "id": row.id, "tool": row.tool, "title": proposal["title"], "subject": proposal["subject"],
        "details": proposal["details"], "note": proposal["note"], "defaults": proposal["defaults"],
        "url": link(row), "status": "expired" if expired(row) else row.status,
        "options": {"revisable": bool(proposal["params"].get("parent_job_id"))} if row.tool == "draft_interview_questions" else {},
        "result": row.result, "created_at": display_datetime(row.created_at), "progress": live,
    }


def for_messages(db, user_id, messages):
    """Map message ID to its cards, hiding cards whose scope the user no longer has."""
    grouped = {}
    for row in store.actions_for(db, [message.id for message in messages]):
        if row.owner_id == user_id and visible(db, user_id, row.proposal):
            grouped.setdefault(row.message_id, []).append(describe(row, progress(db, row)))
    return grouped


# ---- Confirmation (writes through existing domain services) -------------------------------------

def run_decision(db, auth, proposal, edits, key):
    params = proposal["params"]
    request = DecisionRequest(review_context=params["review_context"], recommendation_id=params["recommendation_id"],
        outcome=edits.outcome, remark=edits.remark, confirmed=True)
    review.decide(db, auth, proposal["application_id"], request, key)
    receipt = review.store.receipt(db, proposal["application_id"], key)
    return {"outcome": edits.outcome, "decision_id": receipt.id if receipt else None}


def run_reassessment(db, auth, proposal, edits, key):
    params = proposal["params"]
    if params["scope"] == "matching":
        job = matching.enqueue(db, auth, proposal["application_id"], params["document_id"],
            MatchingRequest(extraction_id=params["extraction_id"]), key)
    else:
        job = review.enqueue(db, auth, proposal["application_id"],
            RecommendationRequest(screening_result_id=params["screening_result_id"]), key)
    return {"job_id": job["id"], "scope": params["scope"]}


def run_interview(db, auth, proposal, edits, key):
    params = proposal["params"]
    revise = bool(edits.instruction and params["parent_job_id"])
    request = DraftRequest(revision=params["revision"], application_id=proposal["application_id"],
        question_count=edits.question_count, parent_job_id=params["parent_job_id"] if revise else None,
        instruction=edits.instruction if revise else "")
    job = drafting.enqueue(db, auth, proposal["vacancy_id"], params["configuration_id"], "interview", request, key)
    return {"job_id": job["id"]}


def run_revision(db, auth, proposal, edits, key):
    params = proposal["params"]
    request = DraftRequest(revision=params["revision"], short_brief=params["short_brief"],
        parent_job_id=params["parent_job_id"], instruction=edits.instruction)
    job = drafting.enqueue(db, auth, proposal["vacancy_id"], params["configuration_id"], "vacancy", request, key)
    return {"job_id": job["id"]}


def run_salary(db, auth, proposal, edits, key):
    params = proposal["params"]
    if proposal["vacancy_id"] is None:
        # Market research has no vacancy revision; revision only satisfies the shared request contract.
        request = ResearchRequest(revision=1, public_search_confirmed=True, **edits.model_dump())
        job = salary.enqueue_market(db, auth, MarketRole.model_validate(params["role"]), request, key)
        return {"job_id": job["id"]}
    request = ResearchRequest(revision=params["revision"], public_search_confirmed=True, **edits.model_dump())
    job = salary.enqueue(db, auth, proposal["vacancy_id"], params["configuration_id"], request, key)
    return {"job_id": job["id"]}


def run_discovery(db, auth, proposal, edits, key):
    run = discovery.enqueue(db, auth.user.id, proposal["vacancy_id"], proposal["params"]["configuration_id"], key)
    return {"run_id": run["id"]}


RUNNERS = {
    "record_decision": run_decision,
    "reassess_matching": run_reassessment,
    "draft_interview_questions": run_interview,
    "revise_vacancy_draft": run_revision,
    "start_salary_research": run_salary,
    "find_potential_candidates": run_discovery,
}


def card(db, user_id, identifier, *, lock=False):
    dashboard.staff(db, user_id)
    row = store.action(db, identifier, user_id, lock=lock)
    if row is None or row.deleted_at is not None or store.conversation(db, row.conversation_id, user_id) is None \
            or not visible(db, user_id, row.proposal):
        raise jobs.JobError(404, "Action not found")
    return row


def confirm(db, auth, identifier, payload):
    row = card(db, auth.user.id, identifier, lock=True)
    if row.status == "confirmed":
        return describe(row, progress(db, row))
    if row.status == "dismissed":
        raise jobs.JobError(409, "This card was dismissed. Ask the assistant again for a new one.")
    if expired(row):
        raise jobs.JobError(409, "This card has expired. Ask the assistant again for a fresh one.")
    try:
        edits = EDITS[row.tool].model_validate(payload.edits)
    except ValidationError:
        raise jobs.JobError(422, "Check the values on this card and try again.") from None
    proposal = row.proposal
    try:
        # Domain services lock, validate current state and commit exactly as the staff UI does.
        result = RUNNERS[row.tool](db, auth, proposal, edits, f"assistant-action-{row.id}")
    except domain_errors() as error:
        db.rollback()
        raise jobs.JobError(error.status, error.detail) from None
    except (ValidationError, ValueError):
        db.rollback()
        raise jobs.JobError(409, "This card is out of date. Ask the assistant again for a fresh one.") from None
    row = store.action(db, identifier, auth.user.id, lock=True)
    if row.status == "proposed":
        row.status = "confirmed"
        row.result = {**result, "edits": edits.model_dump(mode="json")}
        audit.record(db, "assistant.action_confirmed", actor_id=auth.user.id, vacancy_id=row.vacancy_id,
            application_id=row.application_id, job_id=result.get("job_id"))
        db.commit()
    return describe(row, progress(db, row))


def read(db, user_id, identifier):
    row = card(db, user_id, identifier)
    return describe(row, progress(db, row))


def dismiss(db, user_id, identifier):
    row = card(db, user_id, identifier, lock=True)
    if row.status == "confirmed":
        raise jobs.JobError(409, "This action was already confirmed.")
    if row.status == "proposed":
        row.status = "dismissed"
        audit.record(db, "assistant.action_dismissed", actor_id=user_id, vacancy_id=row.vacancy_id,
            application_id=row.application_id)
        db.commit()
    return describe(row)
