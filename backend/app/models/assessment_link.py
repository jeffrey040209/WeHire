"""Administrator-managed external DISC/IQ test links that candidates can choose from."""
from sqlalchemy import CheckConstraint, Identity, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin


class AssessmentLink(SoftDeleteMixin, Base):
    __tablename__ = "assessment_links"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))
    # Also stored as the candidate-reported provider on uploads (assessment_submissions.provider is 32 chars).
    name: Mapped[str] = mapped_column(String(32))
    url: Mapped[str] = mapped_column(String(500))
    __table_args__ = (
        CheckConstraint("kind IN ('disc', 'iq')", name="assessment_link_kind"),
        CheckConstraint("url LIKE 'https://%'", name="assessment_link_https"),
    )
