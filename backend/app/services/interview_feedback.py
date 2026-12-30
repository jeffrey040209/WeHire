"""Interview feedback: each interviewer rates the interview's questions or competencies 1 to 4 and gives an overall call.

Staff choose an interview's form once: the technical questions of the candidate's level, the approved behavioural
competencies, or both. The items are copied then, so every interviewer rates the same list. Before the interview
starts the form follows the Question Bank and the approved competencies; once it starts it holds them as they were
then (the interview's snapshot, see interview_competencies.state_for), so a later rewrite never reaches a held
interview. Once someone saves feedback the copy is fixed, and staff are told if it differs from what was asked. A form opens when the interview starts. An interviewer signed in to WeHire fills in
their own; one without a login uses a personal link HR shares (copied, or emailed from HR's own Gmail), and staff can
enter feedback for anyone, marked as entered by them. Only hiring managers (every interviewer whose role is not HR)
give feedback and are counted; HR interviewers view everyone's but cannot rate. An interviewer sees no one
else's ratings until they submit their own, and submitted feedback is read-only. Links last as many days as admins set
(link_days; 14 until they change it) and stop working when replaced, turned off, or the interview is cancelled.
"""
import html
import secrets
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy import select

from app.core.security import hash_token
from app.crud import interviews as store, review as review_store
from app.models import AppSetting, Application, InterviewFeedback, InterviewFeedbackForm, User, Vacancy
from app.schemas.interview_feedback import MAX_ITEMS, MAX_POINTS
from app.services import audit, google_workspace as google, interview_competencies as competencies
from app.services import interview_email as mail, interview_questions, interviews, pipeline, review

# How long a new personal link works: admins choose it in Administration; links already sent keep their own date.
LINK_DAYS_KEY = "interview.feedback_link_days"
DEFAULT_LINK_DAYS = 14
MIN_LINK_DAYS, MAX_LINK_DAYS = 1, 90
SECTION_PREFIX = {"technical": "t", "hr": "h"}
# The staff decision each choice after a round records on the application: another round or an offer keeps the
# candidate shortlisted (and moves them back if they had been held or rejected).
DECISION_OUTCOME = {"next_round": "shortlist", "offer": "shortlist", "hold": "hold", "reject": "reject"}


def _now():
    return datetime.now(UTC)


def _aware(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)


def _stamp(value):
    """23 Dec 2026, 6:26 PM in Malaysia time, for submitted, saved and link times."""
    if value is None:
        return None
    at = mail.local(value)
    return f"{at.day} {at:%b %Y}, {at.hour % 12 or 12}:{at:%M %p}"


def _opened(row, now=None):
    return _aware(row.starts_at) <= (now or _now())


# ---------- the panel ----------

def interviewer_key(person):
    """An interviewer's identity on one interview: their email in lower case, else their name."""
    email = (person.get("email") or "").strip().casefold()
    return email or "name:" + " ".join((person.get("name") or "").casefold().split())


def gives_feedback(role, fb=None):
    """Interviewers rate unless their role is HR: HR only views. An HR interviewer who already submitted feedback (on an
    older interview) keeps it counted."""
    return (role or "").strip().casefold() != "hr" or (fb is not None and fb.status == "submitted")


def _panel(row, rows):
    """The interview's interviewers in order, then anyone removed from it who already saved feedback."""
    people, seen = [], set()
    for person in row.interviewers or []:
        key = interviewer_key(person)
        if key in seen or key == "name:":
            continue
        seen.add(key)
        people.append({"key": key, "name": person.get("name") or "", "role": person.get("role") or "",
                       "email": (person.get("email") or "").strip() or None, "removed": False,
                       "rates": gives_feedback(person.get("role"), rows.get(key))})
    for key, fb in rows.items():
        if key not in seen and (fb.revision or fb.status == "submitted"):
            people.append({"key": key, "name": fb.interviewer_name, "role": fb.interviewer_role,
                           "email": fb.interviewer_email, "removed": True, "rates": True})
    return people


def _rows(db, interview_id, *, lock=False):
    query = select(InterviewFeedback).where(InterviewFeedback.interview_id == interview_id,
                                            InterviewFeedback.deleted_at.is_(None))
    return {fb.interviewer_key: fb for fb in db.scalars(query.with_for_update() if lock else query)}


def _form(db, interview_id, *, lock=False):
    query = select(InterviewFeedbackForm).where(InterviewFeedbackForm.interview_id == interview_id,
                                                InterviewFeedbackForm.deleted_at.is_(None))
    return db.scalar(query.with_for_update() if lock else query)


def _me(auth, panel):
    """The signed-in user's key when they give feedback on this interview; None for staff who only view."""
    email = (auth.user.email or "").strip().casefold()
    return next((p["key"] for p in panel if p["key"] == email and not p["removed"] and p["rates"]), None) if email else None


def _sees_others(me, rows):
    """An interviewer sees others' feedback only after submitting their own; staff off the panel always do."""
    return me is None or (me in rows and rows[me].status == "submitted")


def progress(db, rows):
    """{interview id: {"form", "submitted", "total"}} for the Interviews tab: how many of those giving feedback have
    submitted."""
    ids = [row.id for row in rows]
    if not ids:
        return {}
    saved = {}
    for fb in db.scalars(select(InterviewFeedback).where(InterviewFeedback.interview_id.in_(ids),
                                                          InterviewFeedback.deleted_at.is_(None))):
        saved.setdefault(fb.interview_id, {})[fb.interviewer_key] = fb
    forms = set(db.scalars(select(InterviewFeedbackForm.interview_id).where(InterviewFeedbackForm.interview_id.in_(ids),
                                                                          InterviewFeedbackForm.deleted_at.is_(None))))
    result = {}
    for row in rows:
        mine = saved.get(row.id, {})
        panel = [p for p in _panel(row, mine) if p["rates"]]
        done = sum(1 for p in panel if p["key"] in mine and mine[p["key"]].status == "submitted")
        result[row.id] = {"form": row.id in forms, "submitted": done, "total": len(panel), "decision": row.decision}
    return result


# ---------- the form ----------

def _suggest(round_name):
    """The form a round's name points to, or None when it does not say."""
    words = set("".join(c if c.isalnum() else " " for c in (round_name or "").casefold()).split())
    technical = bool(words & {"technical", "tech", "coding", "code", "system", "design"})
    people = bool(words & {"hr", "culture", "cultural", "behavioural", "behavioral", "fit"})
    return "both" if technical and people else "technical" if technical else "hr" if people else None


def _candidate_level(db, auth, application):
    """The level the candidate was screened for ("" on a one-level role or before screening)."""
    try:
        level = review.view(db, auth, application.id).get("level") or {}
    except Exception:  # noqa: BLE001 - an unreadable screening only means the level is unknown
        return ""
    return level.get("level") or ""


def _level_name(level):
    return f"{level.title()} " if level else ""


def _technical_items(questions):
    return [{"section": "technical", "key": "t" + q["key"], "title": q.get("skill") or "", "question": q["question"],
             "type": q.get("type") or "", "description": "", "answer": q.get("answer") or "", "solution": q.get("solution") or "",
             "points": list(q.get("key_points") or [])[:MAX_POINTS],
             "levels": list(q.get("answer_levels") or []) if len(q.get("answer_levels") or []) == 4 else [],
             "red_flags": list(q.get("red_flags") or []), "follow_ups": list(q.get("follow_ups") or [])} for q in questions]


def _hr_items(approved):
    return [{"section": "hr", "key": "h" + c["key"], "title": c["name"], "question": c.get("question") or "", "type": "",
             "description": c.get("description") or "", "answer": "", "solution": "", "points": [], "levels": [],
             "red_flags": [], "follow_ups": []} for c in (approved or {}).get("competencies") or [] if c.get("key")]


def _choices(db, auth, row, application, vacancy):
    """What each kind of form would hold for this interview, and why one is unavailable."""
    level = _candidate_level(db, auth, application)
    state = competencies.state_for(db, row) or competencies.question_state(db, vacancy.id)
    chosen, questions = interview_questions.for_feedback(db, vacancy.id, level, state)
    approved = state["competencies"]
    technical, hr = _technical_items(questions), _hr_items(approved)
    if chosen is None:
        why_technical = "The candidate's level isn't known yet, so the form can't pick their questions. Screen the resume first."
    elif not technical:
        why_technical = f"There are no {_level_name(chosen)}technical questions yet. Write them in the vacancy's Interview tab."
    else:
        why_technical = None
    why_hr = None if hr else "Approve the behavioural competencies in the vacancy's Interview tab first."
    return {"suggested": _suggest(row.round_name), "level": chosen if chosen is not None else level,
            "technical": {"count": len(technical), "reason": why_technical, "items": technical},
            "hr": {"count": len(hr), "reason": why_hr, "items": hr}}


def _without_items(choices):
    return {key: {k: v for k, v in value.items() if k != "items"} if isinstance(value, dict) else value
            for key, value in choices.items()}


def _current(db, row, form):
    """The items the form holds for this interview, at the level it was chosen for: the questions as they are now
    before it starts, as they were when it started after that. None when that can't be built (no questions at that
    level, competencies not approved, or an interview held before snapshots were kept), so the saved copy stands."""
    state = competencies.state_for(db, row)
    if state is None:
        return None
    items = []
    for part in ["technical", "hr"] if form.kind == "both" else [form.kind]:
        if part == "technical":
            chosen, questions = interview_questions.for_feedback(db, row.vacancy_id, form.level, state)
            part_items = _technical_items(questions) if chosen is not None else []
        else:
            part_items = _hr_items(state["competencies"])
        if not part_items:
            return None
        items += part_items
    return items[:MAX_ITEMS]


def _items(db, row, form, rows):
    """(items to show, outdated): what the interview asks (see _current) while nobody has saved feedback; after that
    the saved copy, and whether it differs from what the interview asks."""
    current = _current(db, row, form)
    if not _saved_any(rows):
        return (current if current is not None else form.items), False
    return form.items, current is not None and current != form.items


def _saved_any(rows):
    return any(fb.revision or fb.status == "submitted" for fb in rows.values())


def choose_form(db, auth, interview_id, kind):
    row, application, vacancy = interviews._interview(db, auth, interview_id, lock=True)
    interviews._writable(vacancy, row)
    rows = _rows(db, row.id)
    if _saved_any(rows):
        raise interviews.InterviewError(409, "Feedback was already saved on this form, so it can't change.")
    choices = _choices(db, auth, row, application, vacancy)
    parts = ["technical", "hr"] if kind == "both" else [kind]
    for part in parts:
        if choices[part]["reason"]:
            raise interviews.InterviewError(409, choices[part]["reason"])
    items = [item for part in parts for item in choices[part]["items"]][:MAX_ITEMS]
    form = _form(db, row.id, lock=True)
    if form is None:
        form = InterviewFeedbackForm(interview_id=row.id, kind=kind, level=choices["level"] or "", items=items,
                                     chosen_by_id=auth.user.id)
        db.add(form)
    else:
        form.kind, form.level, form.items, form.chosen_by_id = kind, choices["level"] or "", items, auth.user.id
    audit.record(db, "interview.feedback_form_chosen", actor_id=auth.user.id, vacancy_id=vacancy.id,
                 application_id=row.application_id)
    db.commit()
    return view(db, auth, interview_id)


def decide(db, auth, interview_id, payload):
    """Record what happens after this round. Hold and reject (and moving a held or rejected candidate on) are saved as
    the application's staff decision too, as on the review page, so Pipeline and Applications follow."""
    row, application, vacancy = interviews._interview(db, auth, interview_id, lock=True)
    interviews._writable(vacancy, row)
    if not _opened(row):
        raise interviews.InterviewError(409, "Record the decision once the interview has started.")
    outcome, remark = DECISION_OUTCOME[payload.decision], payload.remark or None
    if store.latest_decision(db, application.id) != outcome:
        current = review.view(db, auth, application.id)
        recommendation = (current.get("recommendation") or {}).get("id")
        review_store.add_decision(db, application_id=application.id, recommendation_id=recommendation, actor_id=auth.user.id,
            outcome=outcome, remark=remark, idempotency_key=f"interview-{row.id}-{secrets.token_hex(8)}",
            request_data={"outcome": outcome, "remark": remark, "recommendation_id": recommendation,
                          "review_context": current["review_context"], "interview_id": row.id, "interview_decision": payload.decision})
    row.decision, row.decision_remark, row.decided_by_id, row.decided_at = payload.decision, remark, auth.user.id, _now()
    audit.record(db, "interview.decided", actor_id=auth.user.id, vacancy_id=vacancy.id, application_id=application.id)
    db.commit()
    return view(db, auth, interview_id)


# ---------- reading ----------

def _blank():
    return {"answers": {}, "recommendation": None, "summary": "", "revision": 0, "status": "draft"}


def _feedback(fb):
    if fb is None:
        return _blank()
    return {"answers": fb.answers or {}, "recommendation": fb.recommendation, "summary": fb.summary or "",
            "revision": fb.revision or 0, "status": fb.status}


def _status(fb):
    if fb is None:
        return "not_started"
    return "submitted" if fb.status == "submitted" else "draft" if fb.revision else "not_started"


def _link(fb, now):
    if fb is None or fb.link_hash is None:
        return {"state": "none", "expires": None, "emailed": None}
    state = "revoked" if fb.link_revoked_at else "expired" if _aware(fb.link_expires_at) <= now else "active"
    return {"state": state, "expires": _stamp(fb.link_expires_at), "emailed": _stamp(fb.link_emailed_at)}


def _name(db, user_id):
    user = store.user(db, user_id) if user_id else None
    return interviews._display_name(user) if user else None


def _form_view(db, row, form, rows):
    if form is None:
        return None
    items, outdated = _items(db, row, form, rows)
    return {"kind": form.kind, "level": form.level, "items": items, "outdated": outdated}


def _summary(rows, panel):
    """The panel's submitted feedback at a glance: how many are in, the overall view, and the average 1 to 4 rating of
    the technical questions and of the behavioural competencies (items not asked are left out). Only those giving
    feedback count."""
    raters = {p["key"] for p in panel if p["rates"]}
    submitted = [fb for key, fb in rows.items() if fb.status == "submitted" and key in raters]
    ratings = {"t": [], "h": []}
    for fb in submitted:
        for key, answer in (fb.answers or {}).items():
            if key[:1] in ratings and isinstance(answer, dict) and answer.get("rating"):
                ratings[key[:1]].append(answer["rating"])
    average = lambda values: round(sum(values) / len(values), 1) if values else None  # noqa: E731
    return {"submitted": len(submitted), "total": sum(1 for p in panel if not p["removed"] and p["rates"]),
            "verdict": pipeline.verdict([fb.recommendation for fb in submitted if fb.recommendation]),
            "technical": average(ratings["t"]), "behavioural": average(ratings["h"])}


def _decision(db, row):
    if not row.decision:
        return None
    return {"decision": row.decision, "remark": row.decision_remark or "", "by": _name(db, row.decided_by_id), "at": _stamp(row.decided_at)}


def view(db, auth, interview_id):
    row, application, vacancy = interviews._interview(db, auth, interview_id)
    now = _now()
    form, rows = _form(db, row.id), _rows(db, row.id)
    panel = _panel(row, rows)
    me = _me(auth, panel)
    sees_others = _sees_others(me, rows)
    live = row.status == "scheduled" and vacancy.status != "archived"
    opened = _opened(row, now)
    people = []
    for person in panel:
        fb = rows.get(person["key"])
        mine = person["key"] == me
        visible = mine or sees_others
        status = _status(fb)
        people.append({**person, "is_me": mine, "status": status, "via": fb.via if fb else None,
            "entered_by": _name(db, fb.entered_by_id) if fb and fb.via == "hr" else None,
            "submitted_at": _stamp(fb.submitted_at) if fb else None,
            "updated_at": _stamp(fb.updated_at) if fb and fb.revision else None,
            "link": _link(fb, now), "visible": visible,
            "can_edit": bool(form) and live and opened and visible and status != "submitted" and not person["removed"] and person["rates"],
            "feedback": _feedback(fb) if visible else None})
    hidden = 0 if sees_others else sum(1 for p in people if not p["is_me"] and p["status"] == "submitted")
    name, _, _ = store.candidate(db, application)
    changeable = live and not _saved_any(rows)
    return {
        "interview": interviews.view(db, row, auth, now),
        "candidate": {"name": name or f"Application {application.id}", "application_id": application.id},
        "role": {"title": vacancy.title},
        "form": _form_view(db, row, form, rows),
        "choices": _without_items(_choices(db, auth, row, application, vacancy)) if changeable else None,
        "can_change_form": changeable,
        "open": opened, "opens_at": mail.when(row.starts_at),
        "panel": people, "me": me, "hidden": hidden,
        "can_manage": live,
        "summary": _summary(rows, panel), "decision": _decision(db, row), "can_decide": live and opened,
        "google": interviews.google_status(db, auth),
        "link_days": link_days(db),
    }


# ---------- filling in ----------

def _answers(form, answers):
    """The answers as stored, checked against the form; rows left blank are dropped."""
    items = {item["key"]: item for item in form.items}
    out = {}
    for key, answer in answers.items():
        item = items.get(key)
        if item is None:
            raise interviews.InterviewError(409, "The form changed since you opened it. Reload the page and try again.")
        if any(index >= len(item["points"]) for index in answer.heard):
            raise interviews.InterviewError(422, "A ticked key point is not on this question. Reload the page and try again.")
        if answer.rating is None and not answer.skipped and not answer.heard and not answer.note:
            continue
        out[key] = answer.model_dump()
    return out


def _missing(form, answers, recommendation):
    """What still stops this feedback being submitted, as words."""
    open_items = [item for item in form.items if not ((a := answers.get(item["key"])) and (a["rating"] or a["skipped"]))]
    problems = []
    if open_items:
        what = "question or competency" if len(open_items) == 1 else "questions or competencies"
        problems.append(f"rate {len(open_items)} more {what}, or mark them Didn't ask")
    elif not any(a.get("rating") for a in answers.values()):
        problems.append("rate at least one")
    if recommendation is None:
        problems.append("choose an overall answer")
    return problems


def _write(db, row, vacancy, form, fb, person, payload, *, via, actor_id):
    """Save or submit one interviewer's feedback; the caller holds the interview row lock."""
    if vacancy.status == "archived":
        raise interviews.InterviewError(409, "This vacancy is archived, so its feedback is read-only.")
    if row.status == "cancelled":
        raise interviews.InterviewError(409, "This interview was cancelled, so there is no feedback to give.")
    if form is None:
        raise interviews.InterviewError(409, "The feedback form isn't set up yet." if via == "link" else "Open the feedback page to set up its form first.")
    if not _opened(row):
        raise interviews.InterviewError(409, f"Feedback opens when the interview starts: {mail.when(row.starts_at)}.")
    if fb is not None and fb.status == "submitted":
        raise interviews.InterviewError(409, "This feedback was submitted, so it can't change. Ask HR if something needs correcting.")
    if (fb.revision if fb else 0) != payload.revision:
        raise interviews.InterviewError(409, "This feedback changed since you opened it. Reload the page and try again.")
    if not _saved_any(_rows(db, row.id)) and (current := _current(db, row, form)) is not None and current != form.items:
        # The first save fixes the form at what the interview asks, which is what the page showed. A rating of a
        # question no longer on it means the page was opened before a change: a draft keeps the rest, a submit waits.
        keys = {item["key"] for item in current}
        if payload.submit and set(payload.answers) - keys:
            raise interviews.InterviewError(409, "The interview questions were updated since you opened this form. "
                                                 "Save a draft to keep your ratings and see the new questions, then submit.")
        form.items = current
        payload = payload.model_copy(update={"answers": {k: v for k, v in payload.answers.items() if k in keys}})
    answers = _answers(form, payload.answers)
    if payload.submit and (problems := _missing(form, answers, payload.recommendation)):
        raise interviews.InterviewError(422, "Before you submit, " + " and ".join(problems) + ".")
    if fb is None:
        fb = InterviewFeedback(interview_id=row.id, interviewer_key=person["key"], answers={}, revision=0, status="draft")
        db.add(fb)
    fb.interviewer_name, fb.interviewer_role, fb.interviewer_email = person["name"][:80], person["role"][:80], person["email"]
    fb.answers, fb.recommendation, fb.summary = answers, payload.recommendation, payload.summary
    fb.revision = (fb.revision or 0) + 1
    fb.via = via
    fb.entered_by_id = actor_id if via == "hr" else None
    if via != "link":
        fb.user_id = actor_id
    if payload.submit:
        fb.status, fb.submitted_at = "submitted", _now()
    audit.record(db, "interview.feedback_submitted" if payload.submit else "interview.feedback_saved",
                 actor_id=actor_id, vacancy_id=vacancy.id, application_id=row.application_id)
    db.commit()


def _person(panel, key):
    person = next((p for p in panel if p["key"] == key and not p["removed"]), None)
    if person is None:
        raise interviews.InterviewError(404, "That interviewer is not on this interview. Reload the page.")
    if not person["rates"]:
        raise interviews.InterviewError(409, f"{person['name']} is HR and only views this interview's feedback; hiring managers rate the candidate.")
    return person



def save(db, auth, interview_id, payload):
    """Staff save their own feedback, or another interviewer's when they may see it."""
    row, _, vacancy = interviews._interview(db, auth, interview_id, lock=True)
    rows = _rows(db, row.id, lock=True)
    panel = _panel(row, rows)
    person = _person(panel, payload.interviewer)
    me = _me(auth, panel)
    if person["key"] != me and not _sees_others(me, rows):
        raise interviews.InterviewError(403, "Submit your own feedback first; then you can see and enter other interviewers' feedback.")
    _write(db, row, vacancy, _form(db, row.id), rows.get(person["key"]), person, payload,
           via="self" if person["key"] == me else "hr", actor_id=auth.user.id)
    return view(db, auth, interview_id)


# ---------- personal links ----------

def _link_setting(db):
    return db.scalar(select(AppSetting).where(AppSetting.key == LINK_DAYS_KEY))


def link_days(db):
    """Days a new personal link works: the admins' choice, or 14 if none was saved (or it is out of range)."""
    setting = _link_setting(db)
    days = setting.value.get("days") if setting is not None and isinstance(setting.value, dict) else None
    valid = isinstance(days, int) and not isinstance(days, bool) and MIN_LINK_DAYS <= days <= MAX_LINK_DAYS
    return days if valid else DEFAULT_LINK_DAYS


def link_settings_view(db):
    setting = _link_setting(db)
    who = db.get(User, setting.updated_by_id) if setting is not None and setting.updated_by_id else None
    name = (" ".join(p for p in (who.first_name, who.last_name) if p) or who.email.split("@")[0]) if who else None
    return {"days": link_days(db), "default": DEFAULT_LINK_DAYS, "min": MIN_LINK_DAYS, "max": MAX_LINK_DAYS,
            "built_in": setting is None, "changed_by": name, "changed_at": _stamp(setting.updated_at) if setting else None}


def save_link_settings(db, auth, days):
    """Admins only. Applies to links created from now on; links already sent keep the date they were given."""
    if not auth.is_admin:
        raise interviews.InterviewError(403, "Only admins can change how long feedback links last.")
    setting = _link_setting(db)
    if setting is None:
        db.add(AppSetting(key=LINK_DAYS_KEY, value={"days": days}, updated_by_id=auth.user.id))
    else:
        setting.value, setting.updated_by_id = {"days": days}, auth.user.id
    audit.record(db, "interview.feedback_link_days_changed", actor_id=auth.user.id)
    db.commit()
    return link_settings_view(db)


def _new_link(db, auth, row, rows, person):
    """A fresh link for one interviewer, replacing any earlier one; returns the token, shown once."""
    fb = rows.get(person["key"])
    if fb is not None and fb.status == "submitted":
        raise interviews.InterviewError(409, f"{person['name']} already submitted their feedback.")
    if fb is None:
        fb = InterviewFeedback(interview_id=row.id, interviewer_key=person["key"], interviewer_name=person["name"][:80],
                               interviewer_role=person["role"][:80], interviewer_email=person["email"], answers={},
                               revision=0, status="draft")
        db.add(fb)
    token = secrets.token_urlsafe(32)
    fb.link_hash, fb.link_created_by_id = hash_token(token), auth.user.id
    fb.link_expires_at, fb.link_revoked_at, fb.link_emailed_at = _now() + timedelta(days=link_days(db)), None, None
    return fb, token


def _link_context(db, auth, interview_id, key):
    row, application, vacancy = interviews._interview(db, auth, interview_id, lock=True)
    interviews._writable(vacancy, row)
    if _form(db, row.id) is None:
        raise interviews.InterviewError(409, "Open the feedback page to set up its form before sharing it.")
    rows = _rows(db, row.id, lock=True)
    return row, application, vacancy, rows, _person(_panel(row, rows), key)


def create_link(db, auth, interview_id, key):
    """A new personal link to copy; any earlier link for this interviewer stops working."""
    row, _, vacancy, rows, person = _link_context(db, auth, interview_id, key)
    fb, token = _new_link(db, auth, row, rows, person)
    audit.record(db, "interview.feedback_link_created", actor_id=auth.user.id, vacancy_id=vacancy.id,
                 application_id=row.application_id)
    db.commit()
    return {"path": f"/feedback/{token}", "expires": _stamp(fb.link_expires_at), "feedback": view(db, auth, interview_id)}


def _email(person, sender, candidate, role, row, url, expires):
    first = (person["name"].split() or ["there"])[0]
    subject = f"Interview feedback: {candidate} · {role}"
    when = mail.when(row.starts_at)
    lines = [f"Hi {first},", "",
             f"Please share your feedback on {candidate}'s {row.round_name} for {role} ({when}).", "",
             f"Open your feedback form: {url}", "",
             f"The link is just for you and works until {expires}. You don't need a WeHire account, and other "
             "interviewers' ratings stay hidden.", "", "Thank you,", sender]
    e = html.escape
    body = (f"<p>Hi {e(first)},</p><p>Please share your feedback on <b>{e(candidate)}</b>'s {e(row.round_name)} for "
            f"{e(role)} ({e(when)}).</p><p><a href=\"{e(url, quote=True)}\" style=\"display:inline-block;padding:10px 18px;"
            "border-radius:999px;background:#5b3bd0;color:#ffffff;text-decoration:none;font-weight:600\">Open your feedback "
            f"form</a></p><p style=\"color:#6b6480\">The link is just for you and works until {e(expires)}. You don't need "
            "a WeHire account, and other interviewers' ratings stay hidden.</p><p>Thank you,<br>"
            f"{e(sender)}</p>")
    message = EmailMessage()
    message["To"] = formataddr((person["name"], person["email"]))
    message["Subject"] = subject
    message.set_content("\n".join(lines))
    message.add_alternative(body, subtype="html")
    return message.as_bytes()


def email_link(db, auth, interview_id, key, origin):
    """Email a new personal link from the user's own Gmail; nothing changes when sending fails."""
    row, application, vacancy, rows, person = _link_context(db, auth, interview_id, key)
    if not person["email"]:
        raise interviews.InterviewError(409, f"There is no email address for {person['name']}. Copy the link and send it yourself.")
    token_google, connection = interviews._google(db, auth, google.GMAIL_SCOPE)
    fb, token = _new_link(db, auth, row, rows, person)
    candidate, _, _ = store.candidate(db, application)
    raw = _email(person, interviews.signature_for(db, auth.user)["name"], candidate or "the candidate", vacancy.title, row,
                 f"{origin}/feedback/{token}", _stamp(fb.link_expires_at))
    try:
        google.send_message(token_google, raw)
    except google.GoogleError as error:
        db.rollback()
        raise interviews.InterviewError(error.status, error.detail) from None
    fb.link_emailed_at = _now()
    audit.record(db, "interview.feedback_link_emailed", actor_id=auth.user.id, vacancy_id=vacancy.id,
                 application_id=row.application_id)
    db.commit()
    return {"sent_to": person["email"], "sent_from": connection.google_email, "feedback": view(db, auth, interview_id)}


def revoke_link(db, auth, interview_id, key):
    row, _, vacancy = interviews._interview(db, auth, interview_id, lock=True)
    rows = _rows(db, row.id, lock=True)
    fb = rows.get(_person(_panel(row, rows), key)["key"])
    if fb is not None and fb.link_hash and fb.link_revoked_at is None:
        fb.link_revoked_at = _now()
        audit.record(db, "interview.feedback_link_revoked", actor_id=auth.user.id, vacancy_id=vacancy.id,
                     application_id=row.application_id)
        db.commit()
    return view(db, auth, interview_id)


# ---------- through a personal link (no login) ----------

def _by_link(db, token, *, lock=False):
    """(feedback, interview, vacancy, application) for a working link. With lock, the interview row is locked
    before the feedback row, in the same order as staff changes, so the two never wait on each other."""
    query = select(InterviewFeedback).where(InterviewFeedback.link_hash == hash_token(token),
                                            InterviewFeedback.deleted_at.is_(None))
    fb = db.scalar(query)
    if fb is not None and lock and store.get(db, fb.interview_id, lock=True) is not None:
        fb = db.scalar(query.with_for_update())
    if fb is None:
        raise interviews.InterviewError(404, "This feedback link isn't valid. It may have been replaced by a newer one; ask HR for a new link.")
    if fb.link_revoked_at is not None:
        raise interviews.InterviewError(410, "This feedback link was replaced or turned off. Ask HR for a new one.")
    if _aware(fb.link_expires_at) <= _now():
        raise interviews.InterviewError(410, "This feedback link has expired. Ask HR for a new one.")
    row = store.get(db, fb.interview_id, lock=lock)
    if row is None or row.deleted_at is not None:
        raise interviews.InterviewError(404, "This feedback link isn't valid. It may have been replaced by a newer one; ask HR for a new link.")
    if row.status == "cancelled":
        raise interviews.InterviewError(410, "This interview was cancelled, so there is no feedback to give.")
    if any(p["key"] == fb.interviewer_key and not p["rates"] for p in _panel(row, {fb.interviewer_key: fb})):
        raise interviews.InterviewError(410, "HR no longer needs your feedback for this interview.")
    return fb, row, db.get(Vacancy, row.vacancy_id), db.get(Application, row.application_id)


def public_view(db, token):
    """What the interviewer sees: the candidate's name, the role and round, the form and their own feedback only."""
    fb, row, vacancy, application = _by_link(db, token)
    form = _form(db, row.id)
    shown = _form_view(db, row, form, _rows(db, row.id))
    candidate, _, _ = store.candidate(db, application)
    opened = _opened(row)
    return {"interviewer": {"name": fb.interviewer_name, "role": fb.interviewer_role},
        "candidate": {"name": candidate or "The candidate"}, "role": {"title": vacancy.title},
        "interview": {"round_name": row.round_name, "starts_display": mail.when(row.starts_at),
                      "duration_seconds": row.duration_seconds, "duration_minutes": row.duration_minutes},
        "open": opened, "form": shown and {**shown, "outdated": False}, "feedback": _feedback(fb),
        "submitted_at": _stamp(fb.submitted_at), "expires": _stamp(fb.link_expires_at),
        "can_edit": bool(form) and opened and fb.status != "submitted" and vacancy.status != "archived"}


def public_save(db, token, payload):
    fb, row, vacancy, _ = _by_link(db, token, lock=True)
    person = {"key": fb.interviewer_key, "name": fb.interviewer_name, "role": fb.interviewer_role, "email": fb.interviewer_email}
    _write(db, row, vacancy, _form(db, row.id), fb, person, payload, via="link", actor_id=None)
    return public_view(db, token)
