"""Candidate profiles: people from external vacancies, built from what was read off their resumes.

One row per person. Uploads of the same person (same email on the resume) to several external vacancies
are grouped, and the newest resume that was read is the one shown. Staff only see people screened for
vacancies they are assigned to, as on the Applications page. Nothing here calls the AI: jobs, education,
skills and projects come from the stored resume facts, and LinkedIn/GitHub/portfolio links are found in
the stored resume text.
"""
import io
import re
import zipfile
from datetime import UTC, datetime

from defusedxml import ElementTree
from pypdf import PdfReader

from sqlalchemy import func, select

from app.core.datetime_display import display_datetime
from app.crud import documents as document_store
from app.crud.application_overview import contradicted_applications, labels, score_expression
from app.models import Application, CandidateEvidence, Document, EvidenceExtraction, EvidenceSource, ProcessingJob, Vacancy, VacancyAssignment, VacancyLifecycle
from app.services import experience

LIMIT = 1000


class ProfileError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


# ---------- reading the resume facts ----------

_LINKEDIN = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_%\-]{2,100}", re.I)
_GITHUB = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?![A-Za-z0-9-])", re.I)
_URL = re.compile(r"(?:https?://|www\.)[A-Za-z0-9.-]+\.[A-Za-z]{2,24}(?:/[^\s<>()\[\]\"']*)?", re.I)
_SKIP = re.compile(r"linkedin\.com|github\.com|mailto:|tel:|google\.com/maps|wa\.me|doi\.org", re.I)


def _https(url):
    url = url.rstrip(".,;:/")
    return url if url.lower().startswith("http") else f"https://{url}"


def links_from(text):
    """LinkedIn, GitHub and up to two other web addresses written on the resume, in that order."""
    found, seen = [], set()

    def add(kind, url):
        key = url.lower().split("://", 1)[-1].removeprefix("www.")
        if key not in seen:
            seen.add(key)
            found.append({"kind": kind, "url": url})

    # One of each: resumes often link the same profile twice in slightly different forms.
    for kind, pattern in (("linkedin", _LINKEDIN), ("github", _GITHUB)):
        match = pattern.search(text or "")
        if match:
            add(kind, _https(match.group(0)))
    others = 0
    for match in _URL.finditer(text or ""):
        if others < 2 and not _SKIP.search(match.group(0)):
            add("website", _https(match.group(0)))
            others += 1
    return found[:5]


def file_links(data, file_type, pages=6):
    """Web addresses hidden behind link text in the resume file ("LinkedIn" linking to the profile).
    PDF link annotations on the first pages, or a DOCX file's external hyperlinks. Never raises."""
    found = []
    try:
        if file_type == "pdf":
            for page in PdfReader(io.BytesIO(data)).pages[:pages]:
                for annotation in page.get("/Annots") or []:
                    action = annotation.get_object().get("/A")
                    uri = action.get("/URI") if action else None
                    if uri:
                        found.append(str(uri)[:500])
        elif file_type == "docx":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                root = ElementTree.fromstring(archive.read("word/_rels/document.xml.rels"))
            found = [r.get("Target", "")[:500] for r in root if r.get("TargetMode") == "External" and r.get("Type", "").endswith("/hyperlink")]
    except Exception:  # noqa: BLE001 - a damaged file just shows no extra links
        return []
    return found[:40]


def _month(value):
    if not value or not re.fullmatch(r"\d{4}-\d{2}", value):
        return None
    year, month = map(int, value.split("-"))
    return year * 12 + month - 1


def months_between(start, end, today=None):
    """Whole months from start_month to end_month ("present" counts to this month), counting both ends."""
    first = _month(start)
    now = today or datetime.now(UTC)
    last = now.year * 12 + now.month - 1 if end == "present" else _month(end)
    if first is None or last is None or last < first:
        return None
    return last - first + 1


_CURRENT = re.compile(r"present|current|now|kini|sekarang|today", re.I)


def _is_current(job):
    return job.get("end_month") == "present" or bool(job.get("end_date") and _CURRENT.search(job["end_date"]))


def _job(fact):
    fields = fact.fields or {}
    return {"title": fields.get("title"), "employer": fields.get("employer"), "start": fields.get("start_date"),
        "end": fields.get("end_date"), "current": _is_current(fields), "type": fields.get("employment_type"),
        "months": months_between(fields.get("start_month"), fields.get("end_month")),
        "description": fields.get("description"),
        "_order": _month(fields.get("start_month")) or -1}


_RANK = [(re.compile(r"ph\.?d|doctor", re.I), 6), (re.compile(r"master|m\.?sc|mba|m\.?eng", re.I), 5),
    (re.compile(r"bachelor|degree|b\.?sc|b\.?eng|honou?rs", re.I), 4), (re.compile(r"diploma", re.I), 3),
    (re.compile(r"foundation|matric|a[- ]level|stpm|pre-?u", re.I), 2), (re.compile(r"spm|o[- ]level|igcse", re.I), 1)]


def _rank(qualification):
    return next((rank for pattern, rank in _RANK if pattern.search(qualification or "")), 0)


def _study(fact):
    fields = fact.fields or {}
    return {"institution": fields.get("institution"), "qualification": fields.get("qualification"), "field": fields.get("field"),
        "start": fields.get("start_date"), "end": fields.get("end_date"), "grade": fields.get("grade"),
        "level": _rank(fields.get("qualification"))}


def summarise(facts, text=""):
    """The profile parts read from one resume: jobs newest first, education highest first, skills, projects, links."""
    by = {"skills": [], "employment": [], "projects": [], "education": []}
    for fact in sorted(facts, key=lambda f: (f.category, f.ordinal)):
        by.setdefault(fact.category, []).append(fact)
    jobs = [_job(f) for f in by["employment"]]
    # Current jobs first, then by start month (newest first); jobs without dates keep the resume's order.
    jobs.sort(key=lambda j: (not j["current"], -j["_order"]))
    for job in jobs:
        job.pop("_order")
    education = sorted((_study(f) for f in by["education"]), key=lambda s: -s["level"])
    skills, seen = [], set()
    for fact in by["skills"]:
        name = (fact.fields or {}).get("name")
        if name and name.lower() not in seen:
            seen.add(name.lower())
            skills.append(name)
    projects = [{"name": (f.fields or {}).get("name"), "description": (f.fields or {}).get("description"),
        "technologies": (f.fields or {}).get("technologies") or []} for f in by["projects"]]
    return {"jobs": jobs, "education": education, "skills": skills, "projects": projects, "links": links_from(text)}


# ---------- who the user can see ----------

def _applications(db, user_id):
    """External applications on the user's assigned vacancies; user_id None (Administration) means every one."""
    query = (select(Application, Vacancy).join(Vacancy, Vacancy.id == Application.vacancy_id)
        .join(VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id)
        .where(Application.candidate_user_id.is_(None), VacancyLifecycle.is_external.is_(True)))
    if user_id is not None:
        query = query.where(Application.vacancy_id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)))
    return list(db.execute(query.order_by(Application.id.desc()).limit(LIMIT)).all())


def _latest_extractions(db, app_ids):
    """application id -> (document, extraction id) for each application's newest resume that was read."""
    if not app_ids:
        return {}
    latest_doc = select(func.max(Document.id)).where(Document.application_id.in_(app_ids)).group_by(Document.application_id)
    docs = {d.id: d for d in db.scalars(select(Document).where(Document.id.in_(latest_doc)))}
    if not docs:
        return {}
    runs = dict(db.execute(select(EvidenceExtraction.document_id, func.max(EvidenceExtraction.id))
        .where(EvidenceExtraction.document_id.in_(list(docs))).group_by(EvidenceExtraction.document_id)).all())
    return {doc.application_id: (doc, runs.get(doc.id)) for doc in docs.values()}


def _status(db, app_ids):
    """application id -> recommendation, decision and score, as the Applications page shows them."""
    if not app_ids:
        return {}
    recommendation, decision = labels(contradicted_applications(db, app_ids))
    rows = db.execute(select(Application.id, recommendation.label("r"), decision.label("d"), score_expression().label("s"))
        .where(Application.id.in_(app_ids))).all()
    out = {}
    for row in rows:
        total = (row.s or {}).get("final_total") if isinstance(row.s, dict) else None
        try:
            score = round(float(total), 1) if total is not None else None
        except (TypeError, ValueError):
            score = None
        out[row.id] = {"recommendation": row.r, "decision": row.d, "score": score}
    return out


def person_key(application):
    """The person an upload belongs to: the email read off the resume, else that one upload. Talent-pool matches
    use the same keys (crud.candidate_discovery.person_key), so a match lands on the right row here."""
    return f"email:{application.external_email.lower()}" if application.external_email else f"app:{application.id}"


def headlines(db, app_ids):
    """application id -> current or last job (title, employer, current) read from its newest read resume."""
    extractions = _latest_extractions(db, app_ids)
    runs = {app_id: run for app_id, (_, run) in extractions.items() if run}
    facts = _facts(db, list(runs.values()))
    out = {}
    for app_id, run in runs.items():
        headline = _headline(summarise(facts.get(run, [])))
        if headline: out[app_id] = headline
    return out


def _people(db, user_id):
    """(people, extractions): applications grouped by person (same resume email), newest first in each group.
    Uploads on archived vacancies whose resume was never read are left out: nothing was read from them and an
    archived vacancy cannot screen them again. Read resumes from archived vacancies stay, as a talent pool."""
    rows = _applications(db, user_id)
    extractions = _latest_extractions(db, [a.id for a, _ in rows])
    groups, order = {}, []
    for application, vacancy in rows:
        if vacancy.status == "archived" and not extractions.get(application.id, (None, None))[1]:
            continue
        key = person_key(application)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append((application, vacancy))
    return [groups[key] for key in order], extractions


def _review(group):
    """The newest application on a live vacancy, where staff can open the resume review; None when every one
    of the person's vacancies is archived (read-only history)."""
    application, vacancy = next(((a, v) for a, v in group if v.status != "archived"), (None, None))
    return {"application_id": application.id, "vacancy_id": vacancy.id} if application else None


def _main(group, extractions):
    """The newest application whose resume was read; otherwise the newest one."""
    return next(((a, v) for a, v in group if extractions.get(a.id, (None, None))[1]), group[0])


def _facts(db, extraction_ids):
    if not extraction_ids:
        return {}
    out = {}
    for fact in db.scalars(select(CandidateEvidence).where(CandidateEvidence.extraction_id.in_(extraction_ids))):
        out.setdefault(fact.extraction_id, []).append(fact)
    return out


def _screened_years(db, extractions):
    """application id -> {"field", "specialist"} from the latest screening of its newest resume. Both are
    judged against that vacancy, so they differ between vacancies; None when that screening did not judge
    them (older screenings had no field question). Never replaced by total years, which would mislead."""
    docs = {app_id: doc.id for app_id, (doc, _) in extractions.items() if doc is not None}
    if not docs:
        return {}
    out = {}
    for job in db.scalars(select(ProcessingJob).where(ProcessingJob.application_id.in_(list(docs)),
            ProcessingJob.task_type == "resume.match").order_by(ProcessingJob.id.desc())):
        payload = job.payload or {}
        if job.application_id in out or payload.get("document_id") != docs[job.application_id]:
            continue
        judged = payload.get("relevant_years") is not None
        out[job.application_id] = {"field": payload.get("field_years") if judged else None,
            "specialist": payload.get("relevant_years")}
    return out


def _total_years(facts):
    """Every dated job on the resume, overlapping months counted once, internships included."""
    return experience.counted_years([f.fields for f in facts if f.category == "employment"])


def _name(application):
    return application.external_name or f"Candidate {application.id}"


def _headline(summary):
    job = summary["jobs"][0] if summary["jobs"] else None
    if job is None:
        return None
    return {"title": job["title"], "employer": job["employer"], "current": job["current"]}


def _scope(auth, everyone):
    return None if everyone else auth.user.id


def count(db):
    """People across every external vacancy, for the Administration summary."""
    return len(_people(db, None)[0])


def listing(db, auth, everyone=False):
    people, extractions = _people(db, _scope(auth, everyone))
    app_ids = [a.id for group in people for a, _ in group]
    mains = [_main(group, extractions) for group in people]
    run_ids = [extractions[a.id][1] for a, _ in mains if extractions.get(a.id, (None, None))[1]]
    facts = _facts(db, run_ids)
    status = _status(db, [a.id for a, _ in mains])
    screened = _screened_years(db, {a.id: extractions[a.id] for a, _ in mains if a.id in extractions})
    items = []
    for group, (application, vacancy) in zip(people, mains):
        doc, run = extractions.get(application.id, (None, None))
        summary = summarise(facts.get(run, [])) if run else None
        top = (summary or {}).get("education") or []
        items.append({
            "id": application.id, "person": person_key(application), "name": _name(application),
            "email": application.external_email, "phone": application.external_phone,
            "headline": _headline(summary) if summary else None,
            "field_years": screened.get(application.id, {}).get("field"), "years_for": vacancy.title,
            "education": {"institution": top[0]["institution"], "qualification": top[0]["qualification"]} if top else None,
            "skills": (summary or {}).get("skills", []),
            "vacancies": list(dict.fromkeys(v.title for _, v in group)),
            "applications": len(group),
            "last_screened": display_datetime(max(a.created_at for a, _ in group)),
            "read": bool(run), **status.get(application.id, {}),
        })
    return {"items": items, "limited": len(app_ids) >= LIMIT}


def profile(db, auth, application_id, everyone=False):
    people, extractions = _people(db, _scope(auth, everyone))
    group = next((g for g in people if any(a.id == application_id for a, _ in g)), None)
    if group is None:
        raise ProfileError(404, "Candidate not found")
    app_ids = [a.id for a, _ in group]
    application, vacancy = _main(group, extractions)
    doc, run = extractions.get(application.id, (None, None))
    facts = _facts(db, [run]) if run else {}
    text = "\n".join(db.scalars(select(EvidenceSource.text).where(EvidenceSource.extraction_id == run).order_by(EvidenceSource.id))) if run else ""
    if doc is not None:
        text = "\n".join([text, *file_links(document_store.content(db, doc.id) or b"", doc.file_type)])
    summary = summarise(facts.get(run, []), text) if run else {"jobs": [], "education": [], "skills": [], "projects": [], "links": []}
    status = _status(db, app_ids)
    screened = _screened_years(db, {a: extractions[a] for a in app_ids if a in extractions})
    return {
        "id": application.id, "name": _name(application), "email": application.external_email, "phone": application.external_phone,
        "headline": _headline(summary),
        "field_years": screened.get(application.id, {}).get("field"), "years_for": vacancy.title,
        "total_years": _total_years(facts.get(run, [])) if run else None,
        "read": bool(run),
        "resume": {"file_name": doc.original_filename, "uploaded": display_datetime(doc.created_at)} if doc else None,
        "review": _review(group),
        **summary,
        "applications": [{"application_id": a.id, "vacancy_id": v.id, "vacancy": v.title, "archived": v.status == "archived", "level": a.level or None,
            "uploaded": display_datetime(a.created_at), "field_years": screened.get(a.id, {}).get("field"),
            "specialist_years": screened.get(a.id, {}).get("specialist"), **status.get(a.id, {})} for a, v in group],
    }
