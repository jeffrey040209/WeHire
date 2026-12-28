"""Single-company identity and access foundations with numeric IDs and soft deletion."""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, LargeBinary, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin
from app.models.vacancy import VacancyLifecycle


class User(SoftDeleteMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Candidate contact profile; required at sign-up, empty for staff and older accounts.
    first_name: Mapped[str | None] = mapped_column(String(80))
    last_name: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(32))
    # Staff work details, edited in Settings.
    job_title: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))


class AccountPhoto(SoftDeleteMixin, Base):
    """A person's own profile photo (a small square JPEG). One row per user: removing it empties the image and
    soft-deletes the row, and a new upload reuses it."""
    __tablename__ = "account_photos"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True)
    image: Mapped[bytes] = mapped_column(LargeBinary)


class Role(SoftDeleteMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (CheckConstraint("name IN ('hr', 'hiring_manager', 'candidate')", name="known_role"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True)


class UserRole(SoftDeleteMixin, Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), index=True)


class AuthSession(SoftDeleteMixin, Base):
    __tablename__ = "sessions"
    __table_args__ = (CheckConstraint("expires_at > created_at", name="valid_expiry"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The browser's user agent at sign-in, shown in Settings as the device (e.g. "Chrome on macOS").
    user_agent: Mapped[str | None] = mapped_column(String(300))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, sort_order=900)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=901)


class Vacancy(SoftDeleteMixin, Base):
    __tablename__ = "vacancies"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    # Who created the vacancy: a hiring manager's access is limited to vacancies they created.
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    lifecycle: Mapped["VacancyLifecycle | None"] = relationship("VacancyLifecycle", uselist=False, lazy="selectin")

    @property
    def is_external(self) -> bool:
        return bool(self.lifecycle and self.lifecycle.is_external)

    @property
    def intake_closed_at(self) -> datetime | None:
        return self.lifecycle.intake_closed_at if self.lifecycle is not None else None

    @property
    def status(self) -> str:
        return self.lifecycle.status if self.lifecycle is not None else "draft"

    @status.setter
    def status(self, value: str) -> None:
        if self.lifecycle is None:
            self.lifecycle = VacancyLifecycle(status=value)
        else:
            self.lifecycle.status = value


class VacancyAssignment(SoftDeleteMixin, Base):
    __tablename__ = "vacancy_assignments"
    __table_args__ = (UniqueConstraint("user_id", "vacancy_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)


class Application(SoftDeleteMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("id","vacancy_id",name="uq_application_vacancy_scope"),
        Index("ix_applications_candidate_vacancy_created", "candidate_user_id", "vacancy_id", "created_at"),
        CheckConstraint("(level IS NULL AND level_source IS NULL) OR (level IN ('', 'intern', 'junior', 'senior', 'lead', 'manager') "
                        "AND level_source IN ('experience', 'staff'))", name="application_level"))
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    candidate_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    external_name: Mapped[str | None] = mapped_column(String(255))
    # Read from an external resume's text; portal applications use the candidate account instead.
    external_email: Mapped[str | None] = mapped_column(String(254))
    external_phone: Mapped[str | None] = mapped_column(String(32))
    # Multi-level vacancies only: the level this application is scored against, set from its counted
    # years of experience when matching starts, or by staff (which then sticks).
    level: Mapped[str | None] = mapped_column(String(16))
    level_source: Mapped[str | None] = mapped_column(String(16))
    experience_years: Mapped[float | None] = mapped_column(Numeric(4, 1, asdecimal=False))


class LoginRateLimit(SoftDeleteMixin, Base):
    __tablename__ = "login_rate_limits"
    __table_args__ = (CheckConstraint("attempts > 0", name="positive_attempts"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    bucket_hash: Mapped[str] = mapped_column(String(64), unique=True)
    attempts: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, sort_order=900)


class Administrator(SoftDeleteMixin, Base):
    __tablename__ = "administrators"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True)


class AdminSetup(SoftDeleteMixin, Base):
    __tablename__ = "admin_setup"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)
