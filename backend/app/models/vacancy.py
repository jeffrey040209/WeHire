"""Versioned, internal vacancy configurations; recruitment execution is separate."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin


class VacancyLifecycle(SoftDeleteMixin, Base):
    """One-to-one extension keeps the original vacancies table/column order intact."""
    __tablename__ = "vacancy_lifecycles"
    __table_args__ = (CheckConstraint("status IN ('draft', 'approved', 'archived')", name="vacancy_status"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    is_external: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    intake_closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VacancyConfiguration(SoftDeleteMixin, Base):
    __tablename__ = "vacancy_configurations"
    __table_args__ = (
        UniqueConstraint("vacancy_id", "version"),
        UniqueConstraint("id","vacancy_id",name="uq_configuration_vacancy_scope"),
        CheckConstraint("version > 0 AND revision > 0", name="positive_versions"),
        CheckConstraint("status IN ('draft', 'approved')", name="configuration_status"),
        CheckConstraint("missing_evidence_policy = 'clarify_then_manual_review'", name="missing_evidence_policy"),
        CheckConstraint("work_mode IN ('', 'on_site', 'hybrid', 'remote')", name="work_mode"),
        CheckConstraint("salary_period IN ('month', 'year')", name="salary_period"),
        CheckConstraint("min_cgpa IS NULL OR (min_cgpa >= 0 AND min_cgpa <= 4)", name="min_cgpa"),
        CheckConstraint("min_experience_years IS NULL OR (min_experience_years >= 0 AND min_experience_years <= 50)",
                        name="min_experience_years"),
        CheckConstraint("(salary_min IS NULL OR salary_min >= 0) AND (salary_max IS NULL OR salary_max >= 0) "
                        "AND (salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max)", name="salary_range"),
        CheckConstraint("(status = 'draft' AND approved_by IS NULL AND approved_at IS NULL) OR (status = 'approved' AND approved_by IS NOT NULL AND approved_at IS NOT NULL)", name="approval_record"),
        Index("uq_vacancy_active_draft", "vacancy_id", unique=True,
              postgresql_where=text("status = 'draft' AND deleted_at IS NULL"),
              sqlite_where=text("status = 'draft' AND deleted_at IS NULL")),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    title: Mapped[str] = mapped_column(String(200))
    jd: Mapped[str] = mapped_column(Text, default="", server_default="")
    responsibilities: Mapped[str] = mapped_column(Text, default="", server_default="")
    seniority: Mapped[str] = mapped_column(String(32), default="", server_default="")
    location: Mapped[str] = mapped_column(String(200), default="", server_default="")
    employment_type: Mapped[str] = mapped_column(String(32), default="", server_default="")
    work_mode: Mapped[str] = mapped_column(String(16), default="", server_default="")
    # Staff-set eligibility thresholds; NULL means no threshold. CGPA is on a 4.00 scale.
    min_cgpa: Mapped[float | None] = mapped_column(Numeric(3, 2, asdecimal=False))
    min_experience_years: Mapped[int | None] = mapped_column(Integer)
    # Optional advertised pay range in whole currency units; typed by staff or applied from a reviewed AI proposal.
    salary_min: Mapped[int | None] = mapped_column(Integer)
    salary_max: Mapped[int | None] = mapped_column(Integer)
    salary_currency: Mapped[str] = mapped_column(String(3), default="MYR", server_default="MYR")
    salary_period: Mapped[str] = mapped_column(String(8), default="month", server_default="month")
    # Several levels under one title, e.g. Junior and Senior: [{level, min_years, max_years, salary_min,
    # salary_max}] in level order, each starting where the previous one ends. Empty for one level.
    levels: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"), default=list, server_default=text("'[]'"))
    # The title as advertised (e.g. on JobStreet) and an optional link to the ad.
    posted_title: Mapped[str] = mapped_column(String(200), default="", server_default="")
    ad_url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    missing_evidence_policy: Mapped[str] = mapped_column(String(40), default="clarify_then_manual_review", server_default="clarify_then_manual_review")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # Set when a switch to external opens this version: the approved version whose saved interview
    # questions are copied on approval, if the role form and criteria are still the same.
    interview_source_id: Mapped[int | None] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=900)


class EligibilityRule(SoftDeleteMixin, Base):
    __tablename__ = "eligibility_rules"
    __table_args__ = (UniqueConstraint("id", "configuration_id", name="uq_eligibility_rule_scope"), CheckConstraint("position >= 0", name="rule_position"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    requirement: Mapped[str] = mapped_column(Text)
    # Removing/replacing draft items retains historical rows, so positions may repeat when archived.


class ScreeningCriterion(SoftDeleteMixin, Base):
    __tablename__ = "screening_criteria"
    __table_args__ = (CheckConstraint("weight >= 0 AND weight <= 100", name="criterion_weight"),
        CheckConstraint("position >= 0", name="criterion_position"),
        CheckConstraint("level IN ('', 'intern', 'junior', 'senior', 'lead', 'manager')", name="criterion_level"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # The level whose scorecard this criterion belongs to; '' when the vacancy has one level.
    level: Mapped[str] = mapped_column(String(16), default="", server_default="")


class RatingAnchor(SoftDeleteMixin, Base):
    __tablename__ = "rating_anchors"
    __table_args__ = (CheckConstraint("rating >= 0 AND rating <= 4", name="anchor_rating"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    criterion_id: Mapped[int] = mapped_column(ForeignKey("screening_criteria.id", ondelete="RESTRICT"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
