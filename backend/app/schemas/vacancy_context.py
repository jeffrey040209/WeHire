"""Vacancy project-context selection contracts."""
from pydantic import Field

from app.schemas.vacancy import Input


class ContextSelectionInput(Input):
    document_id: int = Field(gt=0, strict=True)


class FrozenSource(Input):
    """One exact document version and index a drafting job may read. Never re-resolved later."""
    selection_id: int = Field(gt=0)
    document_id: int = Field(gt=0)
    version_id: int = Field(gt=0)
    index_job_id: int = Field(gt=0)


class ContextSnapshot(Input):
    """Frozen drafting inputs: brief revision, retrieval query and pinned sources."""
    configuration_id: int = Field(gt=0)
    configuration_revision: int = Field(gt=0)
    query: str = Field(min_length=1, max_length=4000)
    sources: list[FrozenSource] = Field(default_factory=list, max_length=20)
