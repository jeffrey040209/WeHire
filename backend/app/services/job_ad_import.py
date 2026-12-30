"""Fill a draft's role form from a job ad that HR pasted. One AI call reads the ad; code checks the numbers
against the ad text and builds the form values. Nothing is saved: HR reviews the form and saves it."""
import re

from app.services import ai_models
from app.agents import job_ad_import
from app.agents.model_client import configured
from app.core.config import get_settings
from app.crud import jobs as job_store
from app.schemas.job_ad_import import ImportResult, ImportSnapshot
from app.schemas.vacancy import LEVELS, LevelBand, level_errors
from app.services import audit, jobs, vacancies

TASK = "vacancy.import_ad"


def source(db, user_id, vacancy_id, config_id, *, lock=False):
    vacancy = vacancies.scoped(db, vacancy_id, user_id, lock=lock)
    vacancies.editable(vacancy)
    config = vacancies.get_version(db, vacancy, config_id)
    if config.status != "draft":
        raise jobs.JobError(409, "Only a draft can be filled from a job ad; create a new draft first")
    return vacancy, config


def enqueue(db, auth, vacancy_id, config_id, request, key):
    vacancy, config = source(db, auth.user.id, vacancy_id, config_id, lock=True)
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        raise jobs.JobError(503, "AI is unavailable until the model is configured")
    snapshot = ImportSnapshot(configuration_id=config.id, source_revision=config.revision, text=request.text,
        model=settings.llm_model, base_url=settings.llm_base_url, temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens, timeout_seconds=settings.scorecard_timeout_seconds)
    payload = snapshot.model_dump(mode="json")
    job, created = job_store.insert_once(db, {"requested_by_id": auth.user.id, "vacancy_id": vacancy.id, "application_id": None,
        "task_type": TASK, "payload": payload, "payload_hash": jobs.digest(f"{config.id}:{request.text}"),
        "idempotency_hash": jobs.digest(key), "status": "queued", "attempts": 0,
        "max_attempts": min(settings.job_max_attempts, 2), "available_at": job_store.clock(db)})
    if job.deleted_at is not None or job.task_type != TASK or job.payload.get("text") != request.text \
            or job.payload.get("configuration_id") != config.id:
        raise jobs.JobError(409, "Request key belongs to different work")
    if created:
        audit.job_event(db, job, "job.enqueued")
    db.commit()
    return view(db, auth, job)


def record(db, auth, vacancy_id, config_id, job_id):
    job = job_store.get(db, job_id)
    if job is None or job.task_type != TASK or job.vacancy_id != vacancy_id or job.payload.get("configuration_id") != config_id:
        raise jobs.JobError(404, "Job ad import not found")
    vacancies.get_version(db, vacancies.scoped(db, vacancy_id, auth.user.id), config_id)
    return job


def view(db, auth, job):
    data = jobs.status(db, auth, job.id)
    data["form"] = form_values(job.payload["text"], ImportResult.model_validate(data["result"]).ad) if data.get("result") else None
    return data


def process(context, snapshot):
    context.check()
    return job_ad_import.run(context, snapshot)


def finish(db, job, raw):
    snapshot = ImportSnapshot.model_validate(job.payload)
    result = ImportResult.model_validate(raw)
    if result.configuration_id != snapshot.configuration_id:
        raise ValueError("Job ad import provenance mismatch")
    return result.model_dump(mode="json")


def scope_valid(db, job):
    """Requested by staff assigned to the vacancy, for a version of that vacancy."""
    vacancy = job_store.scoped_vacancy(db, job.requested_by_id, job.vacancy_id)
    return vacancy is not None and vacancy.status != "archived" and job.application_id is None


def _compact(text):
    return re.sub(r"\s+", "", text).casefold()


def stated(number, text):
    """The figure appears in the ad as written: 6500, 6,500 or 6.5k. Guards against invented numbers."""
    ad = _compact(text)
    forms = {f"{number:,}", str(number)}
    if number >= 1000:
        forms.add(f"{number / 1000:g}k")
    return any(form in ad for form in forms)


def cgpa_stated(value, text):
    ad = _compact(text)
    return any(form in ad for form in {f"{value:.2f}", f"{value:.1f}", f"{value:g}"})


def _bullets(items):
    return "\n".join(f"• {item}" for item in items)


def render_jd(ad):
    """Same sections and order as an AI-drafted description, so the formatted view and tech chips work."""
    sections = [("About the Role", ad.about_role), ("Requirements", _bullets(ad.requirements)),
        ("Nice to Have", _bullets(ad.nice_to_have)),
        ("Tech Stack", f"Common for this role: {', '.join(ad.tech_stack)}" if ad.tech_stack else ""),
        ("Employment Details", "\n".join(ad.employment_details)), ("What You'll Gain", _bullets(ad.benefits))]
    return "\n\n".join(f"{name}\n{text.strip()}" for name, text in sections if text.strip())[:20000]


def form_values(text, ad):
    """Role form values to place in the draft (only what the ad states), plus notes for HR to check."""
    values, notes = {}, []
    for key in ("title", "location", "employment_type", "work_mode"):
        if getattr(ad, key):
            values[key] = getattr(ad, key)
    jd, duties = render_jd(ad), _bullets(ad.responsibilities)[:20000]
    if jd:
        values["jd"] = jd
    if duties:
        values["responsibilities"] = duties
    salary = [n for n in (ad.salary_min, ad.salary_max)]
    if any(n is not None for n in salary):
        if any(n is not None and not stated(n, text) for n in salary):
            notes.append("The salary could not be matched to the ad text, so it was left blank.")
            salary = [None, None]
        elif None not in salary and salary[0] > salary[1]:
            notes.append("The salary range in the ad is unclear, so it was left blank.")
            salary = [None, None]
    else:
        notes.append("The ad states no salary.")
    if ad.min_cgpa is not None:
        if cgpa_stated(ad.min_cgpa, text):
            values["min_cgpa"] = round(ad.min_cgpa, 2)
        else:
            notes.append("The minimum CGPA could not be matched to the ad text, so it was left blank.")
    levels = sorted(ad.levels, key=lambda band: LEVELS.index(band.level))
    bands = []
    if len(levels) >= 2:
        try:
            bands = [LevelBand(level=band.level, min_years=band.min_years,
                max_years=levels[index + 1].min_years if index + 1 < len(levels) else None,
                salary_min=salary[0], salary_max=salary[1]) for index, band in enumerate(levels)]
            if level_errors(bands):
                raise ValueError("levels")
        except ValueError:
            bands = []
            notes.append("The levels in the ad could not be turned into year ranges; set them in the form.")
    if bands:
        # Like picking several levels in the form: the role's level is the most junior one.
        values["levels"] = [band.model_dump() for band in bands]
        values["seniority"] = bands[0].level
        if any(n is not None for n in salary):
            notes.append("The ad gives one salary range, so every level starts with it; adjust each level if needed.")
    else:
        if ad.seniority or len(levels) == 1:
            values["seniority"] = ad.seniority or levels[0].level
        years = ad.min_experience_years if ad.min_experience_years is not None else levels[0].min_years if len(levels) == 1 else None
        if years is not None:
            values["min_experience_years"] = years
        if salary[0] is not None:
            values["salary_min"] = salary[0]
        if salary[1] is not None:
            values["salary_max"] = salary[1]
    if any(n is not None for n in salary):
        values["salary_currency"] = ad.salary_currency or "MYR"
        values["salary_period"] = ad.salary_period or "month"
    labels = {"title": "role title", "location": "location", "employment_type": "employment type",
        "work_mode": "work mode", "jd": "job description", "responsibilities": "responsibilities"}
    missing = [label for key, label in labels.items() if key not in values]
    if missing:
        notes.append(f"Not found in the ad: {', '.join(missing)}.")
    return {"values": values, "notes": notes}
