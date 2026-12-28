"""Strict model, job-snapshot and public scorecard generation contracts."""
from decimal import Decimal
from typing import Annotated, Literal
from app.schemas.stored_ai import StoredAICompatibility
from pydantic import Field, model_validator
from app.schemas.vacancy import Input, RuleInput, CriterionInput, RoleBriefInput, RevisionInput
from app.schemas.vacancy_context import ContextSnapshot



class LevelPlan(Input):
    """One level's distinct, scorable expectations, written before that level's criteria."""
    level: Literal["intern", "junior", "senior", "lead", "manager"]
    expectations: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(min_length=1, max_length=15)


class Proposal(Input):
    # Declared first so the model writes each level's plan before any criteria (JSON is generated in
    # schema order). Planning per level stops the second level mirroring the first level's list.
    # Guidance only: applying a proposal saves mandatory rules and criteria, never the plans.
    level_plans: list[LevelPlan] = Field(default_factory=list, max_length=5)
    mandatory_rules: list[RuleInput] = Field(max_length=50)
    # Up to 10 criteria per level and 5 levels, the same cap a saved version allows.
    criteria: list[CriterionInput] = Field(min_length=1, max_length=50)
    assumptions: list[str] = Field(max_length=30)
    unsupported_requirements: list[str] = Field(max_length=30)
    missing_evidence_policy: Literal["clarify_then_manual_review"]

    @model_validator(mode="after")
    def valid_scorecard(self):
        # Cross-group duplicates are also rejected: a mandatory rule must not quietly
        # become a second, weighted copy of the same requirement.
        # Multi-level scorecards repeat a criterion name across levels; within one level it stays unique.
        rules = [item.name.casefold() for item in self.mandatory_rules]
        criteria = [(c.level, c.name.casefold()) for c in self.criteria]
        if len(set(rules)) != len(rules) or len(set(criteria)) != len(criteria) or set(rules) & {name for _, name in criteria}:
            raise ValueError("All rule and criterion names must be unique")
        if any(sum((c.weight for c in self.criteria if c.level == level), Decimal(0)) != Decimal(100) for level in self.levels()):
            raise ValueError("Weights must total exactly 100")
        for c in self.criteria:
            if not c.description or {a.rating for a in c.anchors} != set(range(5)):
                raise ValueError("Each criterion needs a description and all anchors 0–4")
        for note in self.assumptions + self.unsupported_requirements:
            if not note.strip() or len(note) > 2000:
                raise ValueError("Review notes must be nonempty and at most 2000 characters")
        return self

    def levels(self):
        """The levels this proposal scores, in first-seen order ('' for a single-level scorecard)."""
        return list(dict.fromkeys(c.level for c in self.criteria))


class ExternalProposal(Proposal):
    mandatory_rules: list[RuleInput] = Field(max_length=0)


class GenerationRequest(RevisionInput):
    parent_job_id: int | None = Field(default=None, gt=0, strict=True)
    instruction: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def revision_pair(self):
        if bool(self.instruction) != bool(self.parent_job_id):
            raise ValueError("Revision requires both an instruction and a parent proposal")
        return self


class GenerationSnapshot(Input, StoredAICompatibility):
    configuration_id: int = Field(gt=0, strict=True)
    source_revision: int = Field(gt=0, strict=True)
    brief: RoleBriefInput
    is_external: bool = False
    provider: Literal["alibaba"] = "alibaba"
    model: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)

    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout_seconds: int = Field(ge=1, le=300, strict=True)
    parent_job_id: int | None = None
    instruction: str = Field(default="", max_length=4000)
    previous_proposal: Proposal | None = None
    # The vacancy's Knowledge Base files frozen for this job; None on jobs from before the Knowledge Base.
    context: ContextSnapshot | None = None


class GenerationResult(Input, StoredAICompatibility):
    proposal: Proposal
    provider: Literal["alibaba"]
    model: str = Field(min_length=1, max_length=100)
    source_revision: int = Field(gt=0, strict=True)
    configuration_id: int = Field(gt=0, strict=True)
    model_calls: int = Field(ge=1, le=3, strict=True)
    stale_at_completion: bool = False


class ApplyRequest(RevisionInput):
    review_confirmed: Literal[True]
