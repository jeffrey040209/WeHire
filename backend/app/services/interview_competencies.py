"""Interview competencies: what the behavioural round rates for a vacancy, kept apart from the resume scorecard.
One interview_competencies row per vacancy.

The competencies start from the company defaults HR keeps in Administration and are edited per vacancy; staff pick
from a library of suggestions or write their own. Any edit sets them back to draft; staff approve them
before interviews use them. The technical interview is built from questions (see interview_questions), written from
the role's approved scorecard criteria, so it has no criteria of its own here. Technical criteria saved before
that change stay in the technical column, unused except to label the questions written from them.
"""
import secrets
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.datetime_display import display_datetime
from app.crud import jobs as job_store, vacancies as vacancy_store
from app.models import AppSetting, InterviewCompetencies
from app.schemas.interview_competencies import Competency
from app.services import audit, jobs
from app.services.competency_library import LIBRARY

DEFAULTS_KEY = "interview.competencies"

# The company's four core values: integrity, teamwork spirit, efficiency, and continuous learning and growth.
DEFAULT_COMPETENCIES = [
    {"name": "Integrity", "description": "Is honest and does the right thing, even when it is harder.",
     "question": "Tell me about a time you made a mistake that no one else noticed. What did you do?"},
    {"name": "Teamwork spirit", "description": "Works well with others, shares credit and helps the team succeed.",
     "question": "Tell me about a time you helped a teammate succeed on something that wasn't your task. What did you do?"},
    {"name": "Efficiency", "description": "Gets good results with the time and resources available, and looks for faster ways to work.",
     "question": "Tell me about a time you made a task or process faster. What did you change, and what was the result?"},
    {"name": "Continuous learning and growth", "description": "Keeps learning, asks for feedback and improves over time.",
     "question": "What is something you taught yourself in the last year? How did you learn it, and how have you used it since?"},
]


class InterviewSetupError(Exception):
    """A refused change to a vacancy's interview setup (competencies or questions), with its HTTP status."""
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


# ---------- helpers ----------

def _key():
    return secrets.token_hex(4)


def _keyed(items):
    """Items with a key each: kept when sent, new otherwise; duplicate keys get a new one."""
    seen, out = set(), []
    for item in items:
        key = item.get("key")
        if not key or key in seen:
            key = _key()
        seen.add(key)
        out.append({**item, "key": key})
    return out


def _unique_names(items, what):
    names = [item["name"].casefold() for item in items]
    if len(names) != len(set(names)):
        raise InterviewSetupError(422, f"Two {what} have the same name. Give each one a different name.")


def _vacancy(db, auth, vacancy_id, *, lock=False):
    vacancy = vacancy_store.scoped_vacancy(db, vacancy_id, auth.user.id, lock=lock)
    if vacancy is None:
        raise InterviewSetupError(404, "Vacancy not found")
    return vacancy


def _writable(vacancy):
    if vacancy.status == "archived":
        raise InterviewSetupError(409, "This vacancy is archived, so its interview setup is read-only.")


def _approved_configuration(db, vacancy_id):
    return next((v for v in vacancy_store.configurations(db, vacancy_id) if v.status == "approved"), None)


def _role(db, vacancy_id):
    """The approved role configuration, else the newest draft one, for the levels before approval."""
    versions = vacancy_store.configurations(db, vacancy_id)
    return next((v for v in versions if v.status == "approved"), versions[0] if versions else None)


def _levels(config):
    """The levels with their own interview questions: each band of a multi-level role, or [""] for one level."""
    bands = [band.get("level") for band in (config.levels or []) if band.get("level")] if config else []
    return bands if len(bands) > 1 else [""]


def legacy_names(row):
    """Names of technical criteria saved before they were removed, by (level, key) and by key, to label old questions."""
    out = {}
    for item in (row.technical if row else None) or []:
        if item.get("key") and item.get("name"):
            out[item["key"]] = item["name"]
            # Criteria saved without a level were shown under each level with the level's first two letters added.
            for level in ("intern", "junior", "senior", "lead", "manager"):
                out.setdefault(f"{item['key']}{level[:2]}", item["name"])
    return out


def _row(db, vacancy_id, *, lock=False):
    query = select(InterviewCompetencies).where(InterviewCompetencies.vacancy_id == vacancy_id)
    return db.scalar(query.with_for_update() if lock else query)


def _name(db, user_id):
    user = job_store.user(db, user_id) if user_id else None
    if user is None:
        return None
    return " ".join(filter(None, [user.first_name, user.last_name])) or user.email


def _setting(db):
    return db.scalar(select(AppSetting).where(AppSetting.key == DEFAULTS_KEY))


COMPETENCY_FIELDS = ("key", "name", "description", "question")


def _competencies(items):
    """Stored competencies with only today's fields; good / warning signals saved before they were removed are left out."""
    return [{k: item[k] for k in COMPETENCY_FIELDS if k in item} for item in items or []]


def company_defaults(db):
    """The default behavioural competencies: HR's own list from Administration, else the built-in one."""
    setting = _setting(db)
    items = setting.value if setting and isinstance(setting.value, list) and setting.value else DEFAULT_COMPETENCIES
    return [Competency.model_validate({k: v for k, v in item.items() if k != "key"}).model_dump(mode="json", exclude={"key"})
        for item in _competencies(items)]


def library():
    """Competencies staff can pick from when adding one: the built-in defaults, then the suggested list."""
    seen, out = set(), []
    for item in DEFAULT_COMPETENCIES + LIBRARY:
        if item["name"].casefold() not in seen:
            seen.add(item["name"].casefold())
            out.append({k: item[k] for k in ("name", "description", "question")})
    return out


def _job_view(job):
    return {"id": job.id, "status": job.status, "failure_reason": jobs.FAILURE_MESSAGES.get(job.failure_code)} if job else None


# ---------- reading ----------

def view(db, auth, vacancy_id):
    vacancy = _vacancy(db, auth, vacancy_id)
    return _view(db, vacancy)


def _view(db, vacancy):
    row = _row(db, vacancy.id)
    config = _approved_configuration(db, vacancy.id)
    levels = _levels(_role(db, vacancy.id))
    competency_set = {
        "competencies": _competencies(row.competencies) if row else _keyed(company_defaults(db)),
        "status": row.status if row else "new",
        "revision": row.revision if row else 0,
        "approved_at": display_datetime(row.approved_at) if row and row.approved_at else None,
        "approved_by": _name(db, row.approved_by_id) if row and row.status == "approved" else None,
        "updated_at": display_datetime(row.updated_at) if row else None,
    }
    return {
        "competency_set": competency_set,
        "role": {"title": config.title if config else vacancy.title, "levels": [level for level in levels if level],
                 "seniority": (config.seniority if config else "") or ""},
        "role_approved": config is not None,
        "can_edit": vacancy.status != "archived",
        "library": library(),
    }


def approved(db, vacancy_id):
    """The approved competencies of a vacancy, for the behavioural feedback form; None until approved."""
    row = _row(db, vacancy_id)
    if row is None or row.status != "approved":
        return None
    return {"competencies": _competencies(row.competencies)}


# ---------- staff edits ----------

def save(db, auth, vacancy_id, payload):
    vacancy = _vacancy(db, auth, vacancy_id, lock=True)
    _writable(vacancy)
    row = _row(db, vacancy.id, lock=True)
    if (row.revision if row else 0) != payload.revision:
        raise InterviewSetupError(409, "Someone changed these competencies since you opened them. Reload the page and try again.")
    competencies = _keyed([item.model_dump(mode="json") for item in payload.competencies])
    _unique_names(competencies, "competencies")
    if row is None:
        row = InterviewCompetencies(vacancy_id=vacancy.id, technical=[], competencies=competencies,
            status="draft", revision=1, updated_by_id=auth.user.id)
        db.add(row)
    else:
        # Saving the same competencies again keeps the approval.
        if competencies != _competencies(row.competencies):
            row.status, row.approved_by_id, row.approved_at = "draft", None, None
        row.competencies = competencies
        row.revision += 1
        row.updated_by_id = auth.user.id
    audit.record(db, "interview.competencies_saved", actor_id=auth.user.id, vacancy_id=vacancy.id)
    db.commit()
    return _view(db, vacancy)


def approve(db, auth, vacancy_id, revision):
    vacancy = _vacancy(db, auth, vacancy_id, lock=True)
    _writable(vacancy)
    row = _row(db, vacancy.id, lock=True)
    if row is None:
        raise InterviewSetupError(409, "Save the competencies before approving them.")
    if row.revision != revision:
        raise InterviewSetupError(409, "Someone changed these competencies since you opened them. Reload the page and try again.")
    if not row.competencies:
        raise InterviewSetupError(422, "Add at least one competency before approving.")
    if row.status != "approved":
        row.status, row.approved_by_id, row.approved_at = "approved", auth.user.id, datetime.now(UTC)
        audit.record(db, "interview.competencies_approved", actor_id=auth.user.id, vacancy_id=vacancy.id)
    db.commit()
    return _view(db, vacancy)


# ---------- company defaults (Administration) ----------

def defaults_view(db):
    return {"competencies": _keyed(company_defaults(db)), "built_in": _setting(db) is None, "library": library()}


def save_defaults(db, auth, payload):
    items = [item.model_dump(mode="json", exclude={"key"}) for item in payload.competencies]
    _unique_names(items, "competencies")
    setting = _setting(db)
    if setting is None:
        db.add(AppSetting(key=DEFAULTS_KEY, value=items, updated_by_id=auth.user.id))
    else:
        setting.value, setting.updated_by_id = items, auth.user.id
    audit.record(db, "interview.competencies_updated", actor_id=auth.user.id)
    db.commit()
    return defaults_view(db)
