"""Strict model, job-snapshot and public scorecard generation contracts."""
from decimal import Decimal
from typing import Literal
from pydantic import Field, model_validator
from app.schemas.vacancy import Input, RuleInput, CriterionInput, RoleBriefInput, RevisionInput

PROMPT_VERSION = "scorecard-v2"
SCHEMA_VERSION = "scorecard-v1"


class Proposal(Input):
    mandatory_rules: list[RuleInput] = Field(max_length=50)
    criteria: list[CriterionInput] = Field(min_length=1, max_length=30)
    assumptions: list[str] = Field(max_length=30)
    unsupported_requirements: list[str] = Field(max_length=30)
    missing_evidence_policy: Literal["clarify_then_manual_review"]

    @model_validator(mode="after")
    def valid_scorecard(self):
        # Cross-group duplicates are also rejected: a mandatory rule must not quietly
        # become a second, weighted copy of the same requirement.
        names = [item.name.casefold() for item in self.mandatory_rules + self.criteria]
        if len(set(names)) != len(names):
            raise ValueError("All rule and criterion names must be unique")
        if sum((c.weight for c in self.criteria), Decimal(0)) != Decimal(100):
            raise ValueError("Weights must total exactly 100")
        for c in self.criteria:
            if not c.description or {a.rating for a in c.anchors} != set(range(5)):
                raise ValueError("Each criterion needs a description and all anchors 0–4")
        for note in self.assumptions + self.unsupported_requirements:
            if not note.strip() or len(note) > 2000:
                raise ValueError("Review notes must be nonempty and at most 2000 characters")
        return self


class GenerationRequest(RevisionInput):
    parent_job_id: int | None = Field(default=None, gt=0, strict=True)
    instruction: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def revision_pair(self):
        if bool(self.instruction) != bool(self.parent_job_id):
            raise ValueError("Revision requires both an instruction and a parent proposal")
        return self


class GenerationSnapshot(Input):
    configuration_id: int = Field(gt=0, strict=True)
    source_revision: int = Field(gt=0, strict=True)
    brief: RoleBriefInput
    provider: Literal["alibaba"] = "alibaba"
    model: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    prompt_version: str = Field(default=PROMPT_VERSION, min_length=1, max_length=32)
    schema_version: str = Field(default=SCHEMA_VERSION, min_length=1, max_length=32)
    repair_attempts: int = Field(ge=0, le=2, strict=True)
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout_seconds: int = Field(ge=1, le=60, strict=True)
    parent_job_id: int | None = None
    instruction: str = Field(default="", max_length=4000)
    previous_proposal: Proposal | None = None


class GenerationResult(Input):
    proposal: Proposal
    provider: Literal["alibaba"]
    model: str = Field(min_length=1, max_length=100)
    prompt_version: str = Field(min_length=1, max_length=32)
    schema_version: str = Field(min_length=1, max_length=32)
    source_revision: int = Field(gt=0, strict=True)
    configuration_id: int = Field(gt=0, strict=True)
    model_calls: int = Field(ge=1, le=3, strict=True)
    stale_at_completion: bool = False


class ApplyRequest(RevisionInput):
    review_confirmed: Literal[True]


def active_snapshot(snapshot):
    """Use the current contracts at execution, preserving queued task inputs/settings.

    Existing revision labels remain readable metadata, never prompt selectors.
    The stored job payload is not rewritten.
    """
    return snapshot.model_copy(update={"prompt_version": PROMPT_VERSION, "schema_version": SCHEMA_VERSION})
