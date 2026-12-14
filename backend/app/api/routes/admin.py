"""Explicit administrator-only metadata and account management."""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from urllib.parse import urlsplit
from app.models import Application, AssessmentLink, User, Vacancy, VacancyAssignment
from app.crud import administration as _persistence, application_overview, assessment_links as link_store
from typing import Annotated, Literal

from email_validator import EmailNotValidError
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.datetime_display import display_datetime
from app.core.permissions import require_admin, require_admin_mutation
from app.core.security import AuthContext, normalize_email, now, password_hasher, role_names
from app.db.session import get_db_session
from app.services.identity import add_role
from app.services import vacancies as vacancy_service
from app.services import vacancy_overview
from app.schemas.vacancy import RoleBriefInput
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


class AssignmentInput(BaseModel):
    user_id: int = Field(gt=0)
    vacancy_id: int = Field(gt=0)


class TestLinkInput(BaseModel):
    """An external IQ test candidates may take; DISC uses the built-in questionnaire."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["iq"]
    name: str = Field(max_length=32)
    url: str = Field(max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        value = " ".join(value.split())
        if not value:
            raise ValueError("Enter a display name")
        return value

    @field_validator("url")
    @classmethod
    def clean_url(cls, value):
        value = value.strip()
        try:
            url = urlsplit(value)
            url.port
        except ValueError:
            raise ValueError("Enter a valid https:// link") from None
        if url.scheme != "https" or not url.hostname or "." not in url.hostname or url.username or url.password or any(c.isspace() for c in value):
            raise ValueError("Enter a valid https:// link")
        return value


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
    return {name: link_store.active_count(db) if name == "tests" else _persistence.record_count(db, model) for name, model in [
        ("users", User), ("vacancies", Vacancy), ("applications", Application), ("assignments", VacancyAssignment),
        ("tests", AssessmentLink),
    ]}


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
    records, total = page(db, statement, Vacancy, include_archived, limit, offset)
    return envelope([{"id": record.id, "title": record.title, **dates(record)} for record in records], total)


@router.get("/vacancies/{vacancy_id}/overview")
def vacancy_details(vacancy_id: RecordId, version_id: int | None = Query(default=None, gt=0),
                    db: Session = Depends(get_db_session)) -> dict:
    """Read-only preview, mandatory questions and interview questions for any live vacancy."""
    return vacancy_call(vacancy_overview.overview, db, vacancy_id, version_id)


@router.post("/vacancies", status_code=201)
def create_vacancy(payload: VacancyInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    title = payload.title.strip()
    if not title:
        raise HTTPException(422, "Enter a vacancy title")
    result = vacancy_call(vacancy_service.create, db, RoleBriefInput(title=title), auth.user.id)
    record = get_record(db, Vacancy, result["id"])
    return {"id": record.id, "title": record.title, **dates(record)}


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
def applications(include_archived: bool = False, recommendation: Literal["all","priority_review","standard_review","lower_match","requirement_check","processing_issue"] = "all", decision: Literal["all","not_reviewed","shortlist","hold","reject"] = "all", limit: int = Query(default=25, ge=1, le=100),
                 offset: int = Query(default=0, ge=0), configuration_id: int | None = Query(default=None, gt=0),
                 score_order: Literal["default", "desc", "asc"] = "default", db: Session = Depends(get_db_session)) -> dict:
    if score_order != "default" and configuration_id is None:
        raise HTTPException(422, "Select a vacancy scorecard configuration before sorting scores")
    records, total = page(db, application_overview.scored_statement(recommendation,decision,configuration_id,score_order), Application, include_archived, limit, offset)
    items = []
    for record in records:
        user = get_record(db, User, record.candidate_user_id, archived=True)
        vacancy = get_record(db, Vacancy, record.vacancy_id, archived=True)
        items.append({"id": record.id, "candidate_user_id": user.id, "email": user.email, "vacancy_id": vacancy.id, "vacancy_title": vacancy.title, **dates(record), **application_overview.for_application(db,record.id)})
    for item in items:
        calculation = application_overview.score_for_application(db, item["id"])
        item["screening_score"] = ({"final_total": calculation.get("final_total"),
            "earned_points": calculation.get("earned_points"), "assessed_weight": calculation.get("assessed_weight"),
            "status": calculation.get("status")} if calculation else None)
    return {**envelope(items, total), "score_scopes": application_overview.score_scopes(db, include_archived)}


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: RecordId, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    _persistence.archive_record(db, get_record(db, Application, application_id))
    commit(db)


def link_view(record):
    return {"id": record.id, "kind": record.kind, "name": record.name, "url": record.url, **dates(record)}


def unique_link(db, payload, exclude_id=None):
    if link_store.conflict(db, payload.kind, payload.name, payload.url, exclude_id):
        raise HTTPException(409, "An active test of this type already uses that name or link")


@router.get("/tests")
def test_links(q: str = Query(default="", max_length=200), include_archived: bool = False,
               limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
               db: Session = Depends(get_db_session)) -> dict:
    records, total = page(db, link_store.statement(q.strip()), AssessmentLink, include_archived, limit, offset)
    return envelope([link_view(record) for record in records], total)


@router.post("/tests", status_code=201)
def create_test_link(payload: TestLinkInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    unique_link(db, payload)
    record = AssessmentLink(kind=payload.kind, name=payload.name, url=payload.url)
    _persistence.add_record(db, record)
    commit(db)
    return link_view(record)


@router.patch("/tests/{link_id}")
def update_test_link(link_id: RecordId, payload: TestLinkInput, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> dict:
    record = get_record(db, AssessmentLink, link_id)
    if record.kind != "iq":
        raise HTTPException(409,"External DISC test links are retired and cannot be edited")
    unique_link(db, payload, exclude_id=record.id)
    for field, value in (("kind", payload.kind), ("name", payload.name), ("url", payload.url)):
        _persistence.assign_value(record, (field,), value)
    commit(db)
    return link_view(record)


@router.delete("/tests/{link_id}", status_code=204)
def delete_test_link(link_id: RecordId, auth: AuthContext = Depends(require_admin_mutation), db: Session = Depends(get_db_session)) -> None:
    _persistence.archive_record(db, get_record(db, AssessmentLink, link_id))
    commit(db)
