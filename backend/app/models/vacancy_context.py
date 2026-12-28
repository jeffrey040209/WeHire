"""Optional project-document context selected for a vacancy draft.

A selection only references a private library document version. It never copies content and
never grants access: the document owner remains the only user who can read or retrieve it.
Removing a selection soft-deletes this row only; the library document is untouched.
"""
from sqlalchemy import ForeignKey, Identity, Index, Integer, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin


class VacancyContextDocument(SoftDeleteMixin, Base):
    __tablename__ = "vacancy_context_documents"
    __table_args__ = (
        Index("uq_vacancy_context_active", "configuration_id", "document_id", unique=True,
              postgresql_where=text("deleted_at IS NULL"), sqlite_where=text("deleted_at IS NULL")),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("library_documents.id", ondelete="RESTRICT"), index=True)
    # Pinned at selection time; a newer upload is reported as outdated, never substituted.
    version_id: Mapped[int] = mapped_column(ForeignKey("library_versions.id", ondelete="RESTRICT"))
    selected_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    removed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class VacancyKnowledgeDocument(SoftDeleteMixin, Base):
    """A vacancy's Knowledge Base entry: a library file shared with every staff member on the vacancy.

    Files reuse the document library's storage and reading; the entry follows the file's latest version. Removing
    an entry soft-deletes this row only (removed_by records who), never the library file.
    """
    __tablename__ = "vacancy_knowledge_documents"
    __table_args__ = (
        Index("uq_vacancy_knowledge_active", "vacancy_id", "document_id", unique=True,
              postgresql_where=text("deleted_at IS NULL"), sqlite_where=text("deleted_at IS NULL")),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("library_documents.id", ondelete="RESTRICT"))
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    removed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
