"""Shared bounded structured generation; no persistence or approval authority."""

import re
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.rendering import render_prompt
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
    errors = [
        {"type": "unknown_chunk_id", "path": ["citations", index, "chunk_id"]}
        for index, citation in enumerate(proposal.citations)
        if citation.chunk_id not in allowed
    ]
    if errors:
        raise CitationValidationError(errors)
    data = proposal.model_dump()
    selected = dict.fromkeys(c.chunk_id for c in proposal.citations)
    data["citations"] = [{"chunk_id": key, "quote": allowed[key]} for key in selected]
    return VacancyProposal.model_validate(data)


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
            example={
                "title": "Junior Backend Engineer",
                "salary_range": None,
                "about_role": "Contribute to backend services with guidance.",
                "highlights": ["backend services", "Implement and test APIs"],
                "responsibilities": ["Implement and test APIs with senior review."],
                "essential_requirements": ["Demonstrated programming fundamentals."],
                "desirable_requirements": [],
                "skill_tags": [],
                "project_tech_stack": [],
                "common_tech_stack": [
                    "Python", "REST API development (e.g. FastAPI or Flask)",
                    "SQL databases (e.g. PostgreSQL or MySQL)",
                    "Automated testing (e.g. pytest)", "Git",
                ],
                "assumptions": ["Guided delivery is appropriate for junior seniority."],
                "citations": [],
            },
        )
    else:
        values.update(
            criteria=[c.model_dump() for c in snapshot.criteria],
            question_count=snapshot.question_count,
            question_plan=question_plan(snapshot),
            example={
                "question": "How would you investigate a failing API request?",
                "topic": "Debugging",
                "purpose": "Explore a structured investigation approach.",
                "criterion_ids": [],
                "level": "",
                "expected_indicators": [
                    "Reproduce the issue and inspect relevant logs."
                ],
                "follow_ups": [],
            },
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
    recorder = getattr(context, "llm_recorder", None)

    context.check()
    identifier = (
        recorder.start(
            snapshot,
            1,
            None,
            agent_name=f"{snapshot.kind}_drafting",
            purpose="revision" if snapshot.parent_job_id else "generation",
        )
        if recorder
        else None
    )
    observed = CallContext(context, recorder, identifier)

    raw = ""
    try:
        raw = provider.generate(snapshot, messages, observed)
        observed.record_response({})
        context.check()
        proposal = schema.model_validate_json(raw)
        if snapshot.kind == "vacancy":
            proposal = attach_sources(proposal, passages)
        proposal = validate(proposal, snapshot, passages)
        observed.finish("completed", "passed")
        return DraftResult(
            kind=snapshot.kind,
            configuration_id=snapshot.configuration_id,
            source_revision=snapshot.source_revision,
            provider=snapshot.provider,
            model=snapshot.model,
            proposal=proposal.model_dump(),
            source_references=[
                {
                    k: row[k]
                    for k in (
                        "document_id",
                        "version_id",
                        "chunk_id",
                        "location",
                        "page",
                    )
                }
                for row in passages
            ],
            model_calls=1,
        ).model_dump(mode="json")
    except (ValidationError, ValueError, ProviderError) as error:
        invalid = (
            not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        )
        observed.finish(
            "completed" if invalid else "failed",
            "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code,
            validation_errors=feedback(error) if invalid else None,
        )
        if not invalid:
            raise
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
