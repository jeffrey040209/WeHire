"""Frozen project-document inputs for AI drafting jobs."""
from pydantic import Field

from app.schemas.vacancy import Input


class FrozenSource(Input):
    """One exact document version and index a drafting job may read. Never re-resolved later.

    selection_id is the vacancy Knowledge Base entry (shared jobs) or a retired private pick (older jobs)."""
    selection_id: int = Field(gt=0)
    document_id: int = Field(gt=0)
    version_id: int = Field(gt=0)
    index_job_id: int = Field(gt=0)


class ContextSnapshot(Input):
    """Frozen drafting inputs: brief revision, retrieval query and pinned sources.

    shared marks sources taken from the vacancy's Knowledge Base; older jobs froze private picks."""
    configuration_id: int = Field(gt=0)
    configuration_revision: int = Field(gt=0)
    query: str = Field(min_length=1, max_length=4000)
    sources: list[FrozenSource] = Field(default_factory=list, max_length=20)
    shared: bool = False
