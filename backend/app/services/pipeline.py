"""The hiring pipeline board: every application on the staff member's live vacancies, placed in one column.

The column is worked out from records WeHire already keeps, never stored:
rejected / on hold (latest staff decision) > hired (the offer was accepted) > interview scheduled (an upcoming
interview) > offer (an offer is being prepared or was sent, or the latest round was decided "make an offer") > interviewed (an interview held, or feedback submitted) > shortlisted (decision) >
AI screened (a current recommendation) > uploaded.
Moving a card uses the existing actions: staff decisions, interview scheduling and offers. Nothing here calls the AI.
"""
from datetime import UTC, datetime

from sqlalchemy import select

from app.crud.application_overview import contradicted_applications, labels, score_expression
from app.models import (Application, BuiltinDiscSubmission, BuiltinIqSubmission, Interview, InterviewFeedback, User,
    Vacancy, VacancyAssignment, VacancyLifecycle)
from app.crud import offers as offer_store
from app.services import candidate_profiles, interview_email, offer_email

LIMIT = 500
SCREENED = {"priority_review", "standard_review", "lower_match", "requirement_check"}
WEIGHTS = {"strong_no": -2, "no": -1, "yes": 1, "strong_yes": 2}


def stage(decision, recommendation, upcoming, held, step=None, offer=None):
    if decision == "reject": return "rejected"
    if decision == "hold": return "on_hold"
    if offer == "accepted": return "hired"
    if upcoming: return "scheduled"
    if offer in ("draft", "sent") or step == "offer": return "offer"
    if held: return "interviewed"
    if decision == "shortlist": return "shortlisted"
    if recommendation in SCREENED: return "screened"
    return "uploaded"


def _short(value):
    at = interview_email.local(value)
    return f"{at:%a} {at.day} {at:%b}, {at:%H:%M}"


def verdict(recommendations):
    """The panel's overall view from submitted feedback: the average answer (strong no -2 ... strong yes +2)."""
    if not recommendations: return None
    mean = sum(WEIGHTS[r] for r in recommendations) / len(recommendations)
    return "Strong yes" if mean >= 1.5 else "Yes" if mean > 0 else "Strong no" if mean <= -1.5 else "No" if mean < 0 else "Mixed"


def interview_for(scheduled, reviewed, now):
    """The interview a card opens: the next one booked, else the latest one held or with submitted feedback."""
    upcoming = next((i for i in scheduled if _aware(i.starts_at) > now), None)
    if upcoming: return upcoming
    held = [i for i in scheduled if _aware(i.starts_at) <= now] + reviewed
    return max(held, key=lambda i: _aware(i.starts_at), default=None)


def next_step(scheduled, upcoming, now):
    """What the latest held round still needs, while no other round is booked: "decide" until staff record a decision,
    then "next_round" (book it) or "offer". None otherwise (hold and reject move the card themselves)."""
    if upcoming:
        return None
    held = [i for i in scheduled if _aware(i.starts_at) <= now]
    if not held:
        return None
    latest = max(held, key=lambda i: _aware(i.starts_at))
    if not latest.decision:
        return "decide"
    return latest.decision if latest.decision in ("next_round", "offer") else None


def offer_card(row, today):
    if row is None:
        return None
    return {"id": row.id, "status": row.status, "reply_by": offer_email.day(row.reply_by) if row.reply_by else None,
        "overdue": row.status == "sent" and row.reply_by is not None and row.reply_by < today}


def board(db, user_id, vacancy_id=None, now=None):
    now = now or datetime.now(UTC)
    live = (select(Vacancy.id, Vacancy.title).join(VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id)
        .join(VacancyAssignment, VacancyAssignment.vacancy_id == Vacancy.id)
        .where(VacancyAssignment.user_id == user_id, VacancyLifecycle.status != "archived").order_by(Vacancy.title))
    vacancies = [{"id": v.id, "title": v.title} for v in db.execute(live)]
    ids = [v["id"] for v in vacancies if vacancy_id in (None, v["id"])]
    if not ids:
        return {"vacancies": vacancies, "items": [], "limited": False}
    recommendation, decision = labels(contradicted_applications(db))
    rows = db.execute(select(Application, User.first_name, User.last_name, recommendation.label("r"), decision.label("d"),
            score_expression().label("s"))
        .outerjoin(User, User.id == Application.candidate_user_id)
        .where(Application.vacancy_id.in_(ids)).order_by(Application.id.desc()).limit(LIMIT)).all()
    app_ids = [row.Application.id for row in rows]
    interviews = {}
    for row in db.scalars(select(Interview).where(Interview.application_id.in_(app_ids), Interview.status == "scheduled")
            .order_by(Interview.starts_at)):
        interviews.setdefault(row.application_id, []).append(row)
    feedback, reviewed = {}, {}
    for interview, answer in db.execute(select(Interview, InterviewFeedback.recommendation)
            .join(InterviewFeedback, InterviewFeedback.interview_id == Interview.id)
            .where(Interview.application_id.in_(app_ids), InterviewFeedback.status == "submitted",
                InterviewFeedback.recommendation.is_not(None))):
        feedback.setdefault(interview.application_id, []).append(answer)
        reviewed.setdefault(interview.application_id, {})[interview.id] = interview
    disc = set(db.scalars(select(BuiltinDiscSubmission.application_id).where(BuiltinDiscSubmission.application_id.in_(app_ids))))
    iq = set(db.scalars(select(BuiltinIqSubmission.application_id).where(BuiltinIqSubmission.application_id.in_(app_ids))))
    roles = candidate_profiles.headlines(db, app_ids)
    offers = offer_store.for_applications(db, app_ids)
    today = interview_email.local(now).date()
    titles = {v["id"]: v["title"] for v in vacancies}
    items = []
    for row in rows:
        app = row.Application
        mine = interviews.get(app.id, [])
        upcoming = next((i for i in mine if _aware(i.starts_at) > now), None)
        held = any(_aware(i.starts_at) <= now for i in mine) or bool(feedback.get(app.id))
        opens = interview_for(mine, list(reviewed.get(app.id, {}).values()), now)
        step = next_step(mine, upcoming, now)
        total = (row.s or {}).get("final_total") if isinstance(row.s, dict) else None
        name = (" ".join(p for p in (row.first_name, row.last_name) if p) if app.candidate_user_id else app.external_name) or f"Candidate {app.id}"
        role = roles.get(app.id)
        offer = offers.get(app.id)
        items.append({"application_id": app.id, "vacancy_id": app.vacancy_id, "vacancy": titles[app.vacancy_id], "name": name,
            "role": role, "level": (app.level or "").title() or None, "years": app.experience_years,
            "score": round(float(total)) if total is not None else None, "recommendation": row.r, "decision": row.d,
            "stage": stage(row.d, row.r, upcoming, held, step, offer.status if offer else None), "interview": _short(upcoming.starts_at) if upcoming else None,
            "interview_id": opens.id if opens else None, "next_step": step, "offer": offer_card(offer, today),
            "verdict": verdict(feedback.get(app.id, [])), "tests": [t for t, done in (("DISC", app.id in disc), ("IQ", app.id in iq)) if done]})
    return {"vacancies": vacancies, "items": items, "limited": len(rows) >= LIMIT}


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=UTC)
