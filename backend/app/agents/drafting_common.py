"""Shared bounded structured generation; no persistence or approval authority."""

import logging
import re
from pydantic import ValidationError
from app.schemas.model_output import list_reply
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError, retry_once
from app.prompts.rendering import render_prompt

logger = logging.getLogger(__name__)
from app.schemas.drafting import (
    VacancyProposal,
    VacancyModelProposal,
    InterviewProposal,
    DraftResult,
    interview_levels,
)


SAFE_FIELDS = {
    "title",
    "about_role",
    "highlights",
    "responsibilities",
    "essential_requirements",
    "desirable_requirements",
    "role_details",
    "seniority",
    "location",
    "employment_type",
    "work_mode",
    "salary_range",
    "minimum",
    "maximum",
    "currency",
    "period",
    "project_tech_stack",
    "common_tech_stack",
    "skill_tags",
    "assumptions",
    "citations",
    "chunk_id",
    "quote",
    "questions",
    "question",
    "topic",
    "purpose",
    "criterion_ids",
    "level",
    "expected_indicators",
    "follow_ups",
}


def thresholds_match(proposal, brief):
    """CGPA stays with the staff role form; years of experience are left to the prompt."""
    lines = [proposal.about_role, *proposal.essential_requirements, *proposal.desirable_requirements]
    return not any(re.search(r"\b(?:cgpa|gpa)\b", line, re.IGNORECASE) for line in lines)


class CitationValidationError(ValueError):
    """Code-controlled diagnostics only; never retain quotations or source text."""

    def __init__(self, errors):
        self.errors = errors[:20]
        super().__init__("invalid_citation")


def attach_sources(proposal, passages):
    """Resolve model-selected IDs only against passages actually sent to this call."""
    allowed = {row["chunk_id"]: row["text"] for row in passages}
    data = proposal.model_dump()
    # An id for a passage this call did not send is dropped; only sent passages are ever attached.
    selected = dict.fromkeys(c.chunk_id for c in proposal.citations if c.chunk_id in allowed)
    data["citations"] = [{"chunk_id": key, "quote": allowed[key]} for key in selected]
    return VacancyProposal.model_validate(data)


_GRADE = re.compile(r"\b(?:cgpa|gpa)\b", re.IGNORECASE)


def _unique(values):
    return list({value.casefold(): value for value in reversed(values)}.values())[::-1]


def settle(proposal, snapshot, passages):
    """Settle what the backend already owns before validate judges a draft, so it never fails on it. Vacancy:
    the salary is staff's (the model's is dropped); a project technology no sent passage names moves to the common
    stack; CGPA/GPA lines are removed (CGPA comes only from the staff form); repeated items are dropped. Interview:
    repeated questions and unknown or other-level criterion ids are dropped, questions for unknown levels are
    dropped and extra questions beyond the count are cut. Too few questions still fails. Returns what changed."""
    changed = []
    if snapshot.kind == "vacancy":
        brief = snapshot.brief
        salary = proposal.salary_range
        if salary and (salary.minimum, salary.maximum, salary.currency, salary.period) != (
                brief.salary_min, brief.salary_max, brief.salary_currency, brief.salary_period):
            proposal.salary_range = None
            changed.append("salary")
        source_text = " ".join(" ".join(row["text"].lower().split()) for row in passages)
        named = [item for item in proposal.project_tech_stack if " ".join(item.lower().split()) in source_text]
        if len(named) != len(proposal.project_tech_stack):
            moved = [item for item in proposal.project_tech_stack if item not in named]
            proposal.project_tech_stack, proposal.common_tech_stack = named, (proposal.common_tech_stack + moved)
            changed.append("project_tech_moved")
        for field in ("essential_requirements", "desirable_requirements"):
            kept = [line for line in getattr(proposal, field) if not _GRADE.search(line)]
            if len(kept) != len(getattr(proposal, field)) and (kept or field == "desirable_requirements"):
                setattr(proposal, field, kept)
                changed.append(f"{field}_grade_removed")
        if _GRADE.search(proposal.about_role):
            sentences = [s for s in re.split(r"(?<=[.!?])\s+", proposal.about_role) if not _GRADE.search(s)]
            if sentences:
                proposal.about_role = " ".join(sentences)
                changed.append("about_role_grade_removed")
        for field in ("responsibilities", "essential_requirements", "desirable_requirements", "skill_tags",
                      "project_tech_stack", "common_tech_stack"):
            values = getattr(proposal, field)
            unique = _unique(values)[:20 if field.endswith("stack") or field == "skill_tags" else 15]
            if unique != values:
                setattr(proposal, field, unique)
                changed.append(f"{field}_deduped")
    else:
        levels = interview_levels(c.level for c in snapshot.criteria)
        criterion_level = {c.criterion_id: c.level for c in snapshot.criteria}
        kept, seen, counts = [], set(), {}
        for q in proposal.questions:
            if q.question.casefold() in seen or (levels and q.level not in levels):
                continue
            ids = list(dict.fromkeys(i for i in q.criterion_ids if i in criterion_level and (not levels or criterion_level[i] == q.level)))
            level = q.level if levels else ""
            if counts.get(level, 0) >= snapshot.question_count:
                continue
            counts[level] = counts.get(level, 0) + 1
            seen.add(q.question.casefold())
            q.criterion_ids = ids
            kept.append(q)
        if len(kept) != len(proposal.questions):
            changed.append("questions_settled")
        if kept:
            proposal.questions = kept
    return changed


def validate(proposal, snapshot, passages):
    if snapshot.kind == "vacancy":
        brief = snapshot.brief
        salary = proposal.salary_range
        if salary and (
            salary.minimum,
            salary.maximum,
            salary.currency,
            salary.period,
        ) != (
            brief.salary_min,
            brief.salary_max,
            brief.salary_currency,
            brief.salary_period,
        ):
            raise ValueError("unsupported_salary")
        allowed = {row["chunk_id"]: row["text"] for row in passages}
        # Project stack must be literally named in an authorised passage sent to this call.
        source_text = " ".join(
            " ".join(text.lower().split()) for text in allowed.values()
        )
        if any(
            " ".join(item.lower().split()) not in source_text
            for item in proposal.project_tech_stack
        ):
            raise ValueError("unsupported_project_tech")
        seen = set()
        citations = []
        errors = []
        for index, citation in enumerate(proposal.citations):
            # Validate every citation before deduplication. A shared source chunk
            # can legitimately support several different exact quotations.
            if citation.chunk_id not in allowed:
                errors.append(
                    {
                        "type": "unknown_chunk_id",
                        "path": ["citations", index, "chunk_id"],
                    }
                )
                continue
            if citation.quote not in allowed[citation.chunk_id]:
                errors.append(
                    {"type": "quote_not_found", "path": ["citations", index, "quote"]}
                )
                continue
            key = (citation.chunk_id, citation.quote)
            if key not in seen:
                seen.add(key)
                citations.append(citation)
        if errors:
            raise CitationValidationError(errors)
        proposal.citations = citations
        for field in (
            "responsibilities",
            "essential_requirements",
            "desirable_requirements",
            "skill_tags",
            "project_tech_stack",
            "common_tech_stack",
        ):
            values = getattr(proposal, field)
            if len({v.casefold() for v in values}) != len(values):
                raise ValueError("duplicate_item")
        if not thresholds_match(proposal, snapshot.brief):
            raise ValueError("threshold_mismatch")
    else:
        levels = interview_levels(c.level for c in snapshot.criteria)
        criterion_level = {c.criterion_id: c.level for c in snapshot.criteria}
        if len({q.question.casefold() for q in proposal.questions}) != len(
            proposal.questions
        ):
            raise ValueError("duplicate_question")
        for q in proposal.questions:
            if (
                len(set(q.criterion_ids)) != len(q.criterion_ids)
                or not set(q.criterion_ids) <= criterion_level.keys()
            ):
                raise ValueError("invalid_criterion_id")
        if levels:
            # Each level gets its own questions, and they assess only that level's scorecard.
            if any(q.level not in levels for q in proposal.questions):
                raise ValueError("invalid_level")
            if any(sum(q.level == level for q in proposal.questions) != snapshot.question_count for level in levels):
                raise ValueError("question_count_mismatch")
            if any(criterion_level[i] != q.level for q in proposal.questions for i in q.criterion_ids):
                raise ValueError("invalid_criterion_id")
            proposal.questions.sort(key=lambda q: levels.index(q.level))
        else:
            if len(proposal.questions) != snapshot.question_count:
                raise ValueError("question_count_mismatch")
            for q in proposal.questions:
                q.level = ""
    return proposal


def feedback(error):
    if isinstance(error, CitationValidationError):
        return error.errors
    if isinstance(error, ValidationError):
        return [
            {
                "type": e["type"],
                "path": [
                    p if isinstance(p, int) or p in SAFE_FIELDS else "unknown_field"
                    for p in e["loc"]
                ],
            }
            for e in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:20]
        ]
    return [
        {
            "type": (
                str(error)
                if str(error)
                in {
                    "duplicate_citation",
                    "invalid_citation",
                    "duplicate_item",
                    "question_count_mismatch",
                    "invalid_level",
                    "duplicate_question",
                    "invalid_criterion_id",
                    "unsupported_role_details",
                    "unsupported_project_tech",
                    "threshold_mismatch",
                    "unsupported_salary",
                }
                else "invalid_model_output"
            )
        }
    ]


def question_plan(snapshot):
    levels = interview_levels(c.level for c in snapshot.criteria)
    if not levels:
        return f"{snapshot.question_count} questions for this single-level role; leave level empty."
    return (f"{snapshot.question_count} questions for each level: {', '.join(levels)} "
        f"({snapshot.question_count * len(levels)} in total). Set level on every question and cite only "
        "that level's criterion IDs.")


def generate(context, snapshot, prompts, *, passages=(), provider=None):
    schema = VacancyModelProposal if snapshot.kind == "vacancy" else InterviewProposal
    brief = snapshot.brief.model_dump()
    if snapshot.kind == "vacancy" and snapshot.short_brief.strip() and not snapshot.instruction:
        # A fresh draft writes the description from the basics and short brief. The saved description is an
        # earlier attempt; showing it to the model makes it copy that attempt instead of the new brief.
        brief.update(jd="", responsibilities="")
    values = {
        "brief": brief,
        "instruction": snapshot.instruction,
        "previous_proposal": snapshot.previous_proposal,
        "output_schema": schema.model_json_schema(),
    }
    if snapshot.kind == "vacancy":
        values.update(
            short_brief=snapshot.short_brief,
            passages=list(passages),
        )
    else:
        values.update(
            criteria=[c.model_dump() for c in snapshot.criteria],
            question_count=snapshot.question_count,
            question_plan=question_plan(snapshot),
        )
    if snapshot.kind == "vacancy" and values["previous_proposal"]:
        values["previous_proposal"] = {
            **{
                key: value
                for key, value in values["previous_proposal"].items()
                if key not in {"role_details", "missing_details"}
            },
            "citations": [
                {"chunk_id": c["chunk_id"]}
                for c in values["previous_proposal"].get("citations", [])
            ],
        }
    messages = [
        {"role": "system", "content": prompts.SYSTEM_PROMPT},
        {"role": "user", "content": render_prompt(prompts.PROMPT, **values)},
    ]
    provider = provider or AlibabaProvider()

    def parse(raw):
        if snapshot.kind != "vacancy":
            raw = list_reply(raw, "questions", "question", assumptions=[])
        proposal = schema.model_validate_json(raw)
        if snapshot.kind == "vacancy":
            proposal = attach_sources(proposal, passages)
        if changed := settle(proposal, snapshot, passages):
            logger.info("Draft settled: kind=%s configuration_id=%s changes=%s", snapshot.kind, snapshot.configuration_id, changed)
        return validate(proposal, snapshot, passages)

    proposal, calls = retry_once(context, snapshot, messages, parse, provider=provider, agent_name=f"{snapshot.kind}_drafting",
        purpose="revision" if snapshot.parent_job_id else "generation", feedback=feedback, log=lambda number, issues: None)
    return DraftResult(
        kind=snapshot.kind,
        configuration_id=snapshot.configuration_id,
        source_revision=snapshot.source_revision,
        provider=snapshot.provider,
        model=snapshot.model,
        proposal=proposal.model_dump(),
        source_references=[
            {k: row[k] for k in ("document_id", "version_id", "chunk_id", "location", "page")}
            for row in passages
        ],
        model_calls=calls,
    ).model_dump(mode="json")
