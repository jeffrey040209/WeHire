"""Explicit administrator-only metadata and account management."""
import csv
from io import BytesIO, StringIO
from textwrap import wrap

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models import Application, User, Vacancy, VacancyAssignment, VacancyLifecycle
from app.crud import administration as _persistence, application_overview
from typing import Annotated, Literal

from email_validator import EmailNotValidError
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field, SecretStr

from app.core.datetime_display import display_datetime
from app.core.permissions import require_admin, require_admin_mutation
from app.core.security import AuthContext, normalize_email, now, password_hasher, role_names
from app.db.session import get_db_session
from app.services.identity import add_role
from app.services import vacancies as vacancy_service
from app.services import vacancy_overview
from app.schemas.vacancy import CreateVacancyInput
from app.api.errors import vacancy_call

router = APIRouter(prefix="/admin", tags=["administration"], dependencies=[Depends(require_admin)])
RecordId = Annotated[int, Path(gt=0)]
RoleName = Literal["hr", "hiring_manager", "candidate"]


class UserInput(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr = Field(min_length=6, max_length=128)
    role: RoleName
    is_admin: bool = False


class EnabledInput(BaseModel):
    enabled: bool


class RoleInput(BaseModel):
    role: RoleName


class PasswordInput(BaseModel):
    password: SecretStr = Field(min_length=6, max_length=128)


class VacancyInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class CreateVacancyAdminInput(VacancyInput):
    is_external: bool = Field(default=False, strict=True)


class AssignmentInput(BaseModel):
    user_id: int = Field(gt=0)
    vacancy_id: int = Field(gt=0)


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Record already exists or conflicts with related data") from None


def get_record(db, model, identifier, archived=False):
    record = _persistence.record_by_id(db, archived, identifier, model)
    if record is None:
        raise HTTPException(404, "Record not found")
    return record


def dates(record):
    return {key: display_datetime(getattr(record, key)) for key in ["created_at", "updated_at", "deleted_at"]}


def user_view(db, user):
    admin = _persistence.administrator_id(db, user) is not None
    return {"id": user.id, "email": user.email, "is_active": user.is_active,
            "roles": sorted(role_names(db, user.id)), "is_admin": admin, **dates(user)}


def page(db, statement, model, include_archived, limit, offset):
    statement = _persistence.active_statement(statement,model,include_archived)
    count = _persistence.page_count(db, include_archived, statement)
    rows = list(_persistence.page_rows(db, include_archived, offset, limit, statement, model))
    return rows, count


def envelope(items, total):
    return {"items": items, "total": total, "timezone": "Asia/Kuala_Lumpur"}


def lock_admin_state(db):
    state = _persistence.lock_setup_state(db)
    if state is None:
        raise HTTPException(503, "Apply database migrations first")
    return state


def admin_link(db, user_id):
    return _persistence.administrator_for_user(db, user_id)


def protect_last_admin(db, user):
    lock_admin_state(db)
    if user.is_active and admin_link(db, user.id) is not None:
        count = _persistence.active_administrator_count(db)
        if count <= 1:
            raise HTTPException(409, "Keep at least one active administrator")


@router.get("/summary")
def summary(db: Session = Depends(get_db_session)) -> dict:
    counts = {name: _persistence.record_count(db, model) for name, model in [
        ("users", User), ("applications", Application), ("assignments", VacancyAssignment),
    ]}
    # Match the vacancy list: staff-archived (read-only) vacancies count as archived too.
    return {**counts, "vacancies": db.scalar(select(func.count()).select_from(not_archived(select(Vacancy)).subquery()))}


def not_archived(statement):
    """Hide staff-archived vacancies; admin-archived (soft-deleted) ones are already hidden by default."""
    return statement.where(~Vacancy.lifecycle.has(VacancyLifecycle.status == "archived"))


@router.get("/users")
def users(q: str = Query(default="", max_length=254), kind: Literal["all", "staff", "candidate"] = "all",
          include_archived: bool = False, limit: int = Query(default=25, ge=1, le=100),
          offset: int = Query(default=0, ge=0), db: Session = Depends(get_db_session)) -> dict:
    statement = _persistence.user_statement(q,kind)
    records, total = page(db, statement, User, include_archived, limit, offset)
    return envelope([user_view(db, record) for record in records], total)


@router.post("/users", status_code=201)
def create_user(payload: UserInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    if payload.is_admin and payload.role == "candidate":
        raise HTTPException(409, "Candidate accounts cannot be administrators")
    try:
        email = normalize_email(payload.email)
    except EmailNotValidError:
        raise HTTPException(422, "Enter a valid email address") from None
    if _persistence.reserved_email_id(db, email) is not None:
        raise HTTPException(409, "Email is already reserved by an existing or archived account")
    user = _persistence.make_user(email=email, password_hash=password_hasher.hash(payload.password.get_secret_value()))
    _persistence.add_record(db, user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email is already reserved by another account") from None
    add_role(db, user, payload.role)
    if payload.is_admin:
        lock_admin_state(db)
        _persistence.add_record(db, _persistence.make_administrator(user_id=user.id))
    commit(db)
    return user_view(db, user)


@router.put("/users/{user_id}/administrator")
def set_administrator(user_id: RecordId, payload: EnabledInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    lock_admin_state(db)
    user = get_record(db, User, user_id)
    if payload.enabled:
        if not user.is_active or not role_names(db, user.id).intersection({"hr", "hiring_manager"}):
            raise HTTPException(409, "Administrator access requires an active staff account")
        link = _persistence.administrator_with_history(db, user)
        if link:
            _persistence.assign_value(link, ('deleted_at',), None)
        else:
            _persistence.add_record(db, _persistence.make_administrator(user_id=user.id))
    else:
        protect_last_admin(db, user)
        link = admin_link(db, user.id)
        if link:
            _persistence.archive_record(db, link)
    commit(db)
    return user_view(db, user)


@router.patch("/users/{user_id}/status")
def user_status(user_id: RecordId, payload: EnabledInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    user = get_record(db, User, user_id)
    if not payload.enabled:
        protect_last_admin(db, user)
        _persistence.revoke_user_sessions(db, user.id, now())
    _persistence.assign_value(user, ('is_active',), payload.enabled)
    commit(db)
    return user_view(db, user)


@router.put("/users/{user_id}/password", status_code=204)
def set_password(user_id: RecordId, payload: PasswordInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    user = get_record(db, User, user_id)
    _persistence.assign_value(user, ('password_hash',), password_hasher.hash(payload.password.get_secret_value()))
    _persistence.revoke_user_sessions(db, user.id, now())
    commit(db)


@router.post("/users/{user_id}/roles")
def grant_role(user_id: RecordId, payload: RoleInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    lock_admin_state(db)
    user = get_record(db, User, user_id)
    try:
        add_role(db, user, payload.role)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    commit(db)
    return user_view(db, user)


@router.delete("/users/{user_id}/roles/{role}")
def revoke_role(user_id: RecordId, role: RoleName, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    lock_admin_state(db)
    user = get_record(db, User, user_id)
    if admin_link(db, user.id) is not None and not (role_names(db, user.id) - {role}).intersection({"hr", "hiring_manager"}):
        raise HTTPException(409, "Remove administrator access before revoking the last staff role")
    link = _persistence.user_role_by_name(db, user_id, role)
    if link is None:
        raise HTTPException(404, "Role assignment not found")
    _persistence.archive_record(db, link)
    commit(db)
    return user_view(db, user)


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: RecordId, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    user = get_record(db, User, user_id)
    protect_last_admin(db, user)
    _persistence.archive_record(db, user)
    commit(db)


@router.get("/vacancies")
def vacancies(q: str = Query(default="", max_length=200), include_archived: bool = False,
              limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
              db: Session = Depends(get_db_session)) -> dict:
    statement = _persistence.vacancy_statement(q)
    if not include_archived:
        statement = not_archived(statement)
    records, total = page(db, statement, Vacancy, include_archived, limit, offset)
    return envelope([{"id": record.id, "title": record.title, "is_external": record.is_external, "vacancy_status": record.status, **dates(record)} for record in records], total)


@router.get("/vacancies/{vacancy_id}/overview")
def vacancy_details(vacancy_id: RecordId, version_id: int | None = Query(default=None, gt=0),
                    db: Session = Depends(get_db_session)) -> dict:
    """Read-only preview, mandatory questions and interview questions for any live vacancy."""
    return vacancy_call(vacancy_overview.overview, db, vacancy_id, version_id)


@router.post("/vacancies", status_code=201)
def create_vacancy(payload: CreateVacancyAdminInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    title = payload.title.strip()
    if not title:
        raise HTTPException(422, "Enter a vacancy title")
    result = vacancy_call(vacancy_service.create, db, CreateVacancyInput(title=title, is_external=payload.is_external), auth.user.id)
    record = get_record(db, Vacancy, result["id"])
    return {"id": record.id, "title": record.title, "is_external": record.is_external, **dates(record)}


@router.patch("/vacancies/{vacancy_id}")
def update_vacancy(vacancy_id: RecordId, payload: VacancyInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    if not payload.title.strip():
        raise HTTPException(422, "Enter a vacancy title")
    vacancy = vacancy_call(vacancy_service.rename_title, db, vacancy_id, auth.user.id, payload.title.strip())
    return {"id": vacancy.id, "title": vacancy.title, **dates(vacancy)}


@router.delete("/vacancies/{vacancy_id}", status_code=204)
def delete_vacancy(vacancy_id: RecordId, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    vacancy = vacancy_call(vacancy_service.administered, db, vacancy_id, lock=True)
    _persistence.archive_record(db, vacancy)
    commit(db)


@router.get("/assignments")
def assignments(include_archived: bool = False, limit: int = Query(default=25, ge=1, le=100),
                offset: int = Query(default=0, ge=0), db: Session = Depends(get_db_session)) -> dict:
    records, total = page(db, _persistence.record_statement(VacancyAssignment), VacancyAssignment, include_archived, limit, offset)
    items = []
    for record in records:
        user = get_record(db, User, record.user_id, archived=True)
        vacancy = get_record(db, Vacancy, record.vacancy_id, archived=True)
        items.append({"id": record.id, "user_id": user.id, "email": user.email, "vacancy_id": vacancy.id, "vacancy_title": vacancy.title, **dates(record)})
    return envelope(items, total)


@router.post("/assignments", status_code=201)
def assign_vacancy(payload: AssignmentInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    user = get_record(db, User, payload.user_id)
    get_record(db, Vacancy, payload.vacancy_id)
    if not user.is_active or not role_names(db, user.id).intersection({"hr", "hiring_manager"}):
        raise HTTPException(409, "Choose an active staff account")
    record = _persistence.assignment_with_history(db, user, payload)
    if record:
        _persistence.assign_value(record, ('deleted_at',), None)
    else:
        record = _persistence.make_assignment(user_id=user.id, vacancy_id=payload.vacancy_id)
        _persistence.add_record(db, record)
    commit(db)
    return {"id": record.id, "user_id": record.user_id, "vacancy_id": record.vacancy_id}


@router.delete("/assignments/{assignment_id}", status_code=204)
def unassign_vacancy(assignment_id: RecordId, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    _persistence.archive_record(db, get_record(db, VacancyAssignment, assignment_id))
    commit(db)


@router.get("/applications")
def applications(include_archived: bool = False, recommendation: Literal["all","priority_review","standard_review","lower_match","requirement_check","screening_in_progress","processing_issue"] = "all", decision: Literal["all","not_reviewed","shortlist","hold","reject"] = "all", limit: int = Query(default=25, ge=1, le=100),
                 offset: int = Query(default=0, ge=0), configuration_id: int | None = Query(default=None, gt=0),
                 score_order: Literal["default", "desc", "asc"] = "default",
                 applied_order: Literal["asc", "desc"] | None = None, db: Session = Depends(get_db_session)) -> dict:
    if score_order != "default" and configuration_id is None:
        raise HTTPException(422, "Select a vacancy scorecard configuration before sorting scores")
    contradicted = application_overview.contradicted_applications(db)

    def filtered(outcome, order):
        statement = application_overview.scored_statement(recommendation, outcome, configuration_id, order, contradicted)
        if not include_archived:
            # An archived vacancy is closed: its applications leave the default list but are not changed.
            statement = statement.where(Application.vacancy_id.not_in(application_overview.archived_vacancy_ids()))
        return statement

    statement = filtered(decision, "default" if applied_order else score_order)
    if applied_order:
        applied_at = Application.created_at
        statement = statement.order_by(applied_at.asc() if applied_order == "asc" else applied_at.desc())
    records, total = page(db, statement, Application, include_archived, limit, offset)
    # Decision tab counts: every other filter applies, the decision filter itself does not.
    decision_counts = {outcome: _persistence.page_count(db, include_archived, _persistence.active_statement(
        filtered(outcome, "default"), Application, include_archived)) for outcome in ("all", "not_reviewed", "shortlist", "hold", "reject")}
    items = []
    for record in records:
        user = get_record(db, User, record.candidate_user_id, archived=True) if record.candidate_user_id else None
        vacancy = get_record(db, Vacancy, record.vacancy_id, archived=True)
        items.append({"id": record.id, "candidate_user_id": user.id if user else None, "email": user.email if user else record.external_name, "is_external": record.candidate_user_id is None, "vacancy_id": vacancy.id, "vacancy_title": vacancy.title, "vacancy_archived": vacancy.status == "archived", **dates(record), **application_overview.for_application(db,record.id)})
    for item in items:
        calculation = application_overview.score_for_application(db, item["id"])
        item["screening_score"] = ({"final_total": calculation.get("final_total"),
            "earned_points": calculation.get("earned_points"), "assessed_weight": calculation.get("assessed_weight"),
            "status": calculation.get("status")} if calculation else None)
    return {**envelope(items, total), "decision_counts": decision_counts,
            "score_scopes": application_overview.score_scopes(db, include_archived)}


def csv_cell(value):
    if value is None:
        return ""
    text = str(value)
    # Spreadsheet applications may evaluate text that starts with a formula marker.
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def application_workbook(sections):
    from xlsxwriter import Workbook

    output = BytesIO()
    with Workbook(output, {"in_memory": True}) as workbook:
        sheet = workbook.add_worksheet("Application report")
        sheet.hide_gridlines(2)
        sheet.set_column("A:A", 38)
        sheet.set_column("B:B", 16)
        sheet.set_column("C:C", 19)
        sheet.set_column("D:D", 105)
        heading = workbook.add_format({"bold": True, "bg_color": "#432188", "font_color": "#FFFFFF", "valign": "vcenter"})
        body = {"text_wrap": True, "valign": "top", "bottom": 1, "bottom_color": "#E6E0F0"}
        label_style = workbook.add_format({**body, "bold": True, "bg_color": "#F4EFFB"})
        value_style = workbook.add_format(body)
        row = 0
        for title, fields in sections:
            sheet.merge_range(row, 0, row, 3, title, heading)
            sheet.set_row(row, 26)
            row += 1
            for label, *values in fields:
                value = values[-1]
                text = "" if value is None else str(value)
                # Estimate height with a margin for differences between spreadsheet apps.
                line_count = max(len(wrap(label, 30)), sum(max(1, len(wrap(line, 80))) for line in text.splitlines()))
                sheet.set_row(row, max(24, min(409, 16 * line_count + 8)))
                sheet.write_string(row, 0, label, label_style)
                if len(values) == 1:
                    sheet.merge_range(row, 1, row, 3, "", value_style)
                for column, field in enumerate(values[:-1], start=1):
                    sheet.write_string(row, column, field, value_style)
                sheet.write_string(row, len(values), text, value_style)
                row += 1
            row += 1
    return output.getvalue()


@router.get("/applications/{application_id}/export")
def export_application(application_id: RecordId, format: Literal["csv", "xlsx"] = "csv",
                       db: Session = Depends(get_db_session)) -> Response:
    record = get_record(db, Application, application_id)
    vacancy = get_record(db, Vacancy, record.vacancy_id, archived=True)
    user = get_record(db, User, record.candidate_user_id, archived=True) if record.candidate_user_id else None
    labels = application_overview.for_application(db, record.id)
    calculation = application_overview.score_for_application(db, record.id) or {}
    criteria = calculation.get("criteria", [])
    evidence = [criterion for criterion in criteria if criterion.get("rating") and criterion.get("citations")][:3]

    decision = {"shortlist": "Shortlisted", "hold": "On hold", "reject": "Rejected", "not_reviewed": "Not reviewed"}
    final_score = calculation.get("final_total")
    score = f"{final_score} / 100" if final_score is not None else "Unavailable"
    if final_score is None and calculation.get("status") == "partial":
        score = f'{calculation["earned_points"]} / {calculation["assessed_weight"]} assessed points'

    sections = [("WEHIRE APPLICATION REPORT", [
        ("Application ID", record.id),
        ("Candidate", user.email if user else record.external_name),
        ("Vacancy", vacancy.title),
        ("Source", "Candidate portal" if user else "External screening"),
        ("Applied at (Malaysia time)", display_datetime(record.created_at)),
    ]), ("SCREENING & REVIEW", [
        ("Screening score", score),
        ("Score status", calculation.get("status", "Unavailable").capitalize()),
        ("AI recommendation", labels["recommendation"].replace("_", " ").capitalize()),
        ("HR decision", decision[labels["decision"]]),
    ])]
    if criteria:
        assessments = [("Criterion", "Rating", "Weighted score", "Assessment explanation")]
        for criterion in criteria:
            rating = criterion.get("rating") if criterion.get("state") != "unknown" else None
            points = criterion.get("points")
            weight = criterion.get("weight")
            weighted_score = "—"
            if points is not None:
                weighted_score = f"{points} of {weight}" if weight is not None else str(points)
            assessments.append((
                criterion["name"],
                "Not assessed" if rating is None else f"{rating} of 4",
                weighted_score,
                (criterion.get("explanation") or "").replace("**", "") or None,
            ))
        sections.append(("ASSESSMENT DETAILS", assessments))
    sections.append(("KEY RESUME EVIDENCE", [
        (criterion["name"], criterion["citations"][0]["quote"]) for criterion in evidence
    ] or [("Evidence", "No cited evidence available")]))

    if format == "xlsx":
        content = application_workbook(sections)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        output = StringIO(newline="")
        writer = csv.writer(output)
        for index, (title, fields) in enumerate(sections):
            if index:
                writer.writerow([])
            writer.writerow([title, ""])
            writer.writerows(map(csv_cell, row) for row in fields)
        content = "\ufeff" + output.getvalue()
        media_type = "text/csv"

    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="application-{record.id}.{format}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: RecordId, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    _persistence.archive_record(db, get_record(db, Application, application_id))
    commit(db)
