"""Salary Research Agent uses an allowlisted research tool before interpreting its evidence."""

import json
from pydantic import ValidationError
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langsmith import tracing_context
from app.tools.tavily_search import SearchArguments
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts import salary_research as prompts
from app.prompts.rendering import render_prompt
from app.services import salary as salary_service
from app.schemas.salary import (
    Interpretation,
    MarketResult,
    MarketSnapshot,
    ResearchResult,
    PublicSource,
    SalaryProposal,
)
from app.services.salary_scoring import CITATION_REASONS, validate_evidence, calculate

FIELDS = {
    "evidence",
    "source_id",
    "minimum",
    "maximum",
    "currency",
    "period",
    "basis",
    "comparable",
    "reason",
    "quote",
    "summary",
    "limitations",
    "proposal",
    "status",
    "source_ids",
    "rationale",
}


def feedback(error):
    """Value-free diagnostics naming the failing row and field, for validation diagnostics."""
    if isinstance(error, ValidationError):
        return [
            {
                "type": e["type"],
                "path": [
                    p if isinstance(p, int) or p in FIELDS else "unknown_field"
                    for p in e["loc"]
                ],
            }
            for e in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:20]
        ]
    code = str(error) if str(error) in SAFE_ERRORS else "invalid_model_output"
    rejected = getattr(error, "rejected", None)
    if rejected:
        return [{"type": code}] + [
            {"type": reason if reason in CITATION_REASONS else "invalid_model_output",
             "path": ["proposal", "source_ids", index]}
            for index, reason in rejected
        ]
    return [{"type": code}]


SAFE_ERRORS = {
    "unknown_salary_source",
    "duplicate_salary_source",
    "salary_quote_not_found",
    "unsupported_salary_amount",
    "unsupported_salary_currency",
    "unsupported_salary_period",
    "unsupported_salary_basis",
    "missing_salary_proposal",
    "proposal_unit_mismatch",
    "unsupported_proposal_source",
    "insufficient_proposal_sources",
}


def run(context, snapshot, *, search=None, provider=None):
    if search is None:
        search = lambda query, number: salary_service.search_tool(context, query, number)
    provider = provider or AlibabaProvider()
    recorder = getattr(context, "llm_recorder", None)
    identifier = (
        recorder.start(
            snapshot, 1, agent_name="salary_research", purpose="tool_selection"
        )
        if recorder
        else None
    )
    observed = CallContext(context, recorder, identifier)
    tool = StructuredTool.from_function(
        lambda query: search(query, snapshot.queries.index(query) + 1),
        name="tavily_basic_search",
        args_schema=SearchArguments,
        description="Search public salary evidence. Use only the supplied approved query strings, once each.",
    )
    planning_messages = [
        {"role": "system", "content": prompts.TOOL_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"approved_queries": snapshot.queries})},
    ]
    try:
        response = provider.request_tools(snapshot, planning_messages, observed, [tool])
        observed.record_response({})
        context.check()
        calls = response.tool_calls
        if response.invalid_tool_calls or len(calls) != len(snapshot.queries):
            raise ProviderError("invalid_model_output")
        queries = []
        call_ids = set()
        # Validate the entire plan before executing any external search.
        for call in calls:
            if (
                call["name"] != tool.name
                or set(call["args"]) != {"query"}
                or not call["id"]
                or call["id"] in call_ids
            ):
                raise ProviderError("invalid_model_output")
            call_ids.add(call["id"])
            queries.append(SearchArguments.model_validate(call["args"]).query)
        if sorted(queries) != sorted(snapshot.queries):
            raise ProviderError("invalid_model_output")
        observed.finish("completed", "passed")
    except (ValueError, ProviderError) as error:
        invalid = (
            not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        )
        observed.finish(
            "completed" if invalid else "failed",
            "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code,
        )
        if invalid:
            raise ProviderError("invalid_model_output") from None
        raise
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
    sources = []
    seen = set()
    tool_messages = []
    for call in calls:
        context.check()
        with tracing_context(enabled=False, parent=False):
            rows = tool.invoke(call["args"], config={"callbacks": []})
        selected = []
        for row in rows:
            if row["url"] in seen:
                continue
            seen.add(row["url"])
            source = PublicSource(source_id=f"source-{len(sources)+1}", **row)
            sources.append(source)
            selected.append(source.model_dump())
        tool_messages.append(
            ToolMessage(content=json.dumps(selected), tool_call_id=call["id"])
        )
    # No web evidence: avoid spending model tokens on empty research.
    if not sources:
        interpreted = Interpretation(
            proposal=SalaryProposal(
                status="insufficient_evidence",
                minimum=None,
                maximum=None,
                currency=snapshot.currency,
                period=snapshot.period,
                source_ids=[],
                rationale="No usable search sources were returned.",
            ),
            evidence=[],
            summary="No accessible public salary evidence was returned.",
            limitations=["Search returned no usable excerpts."],
        )
    else:
        interpreted = interpret(
            context,
            snapshot,
            sources,
            provider=provider,
            tool_history=[*planning_messages, response, *tool_messages],
        )
    # Market research (a role title, no vacancy version) stores no configuration provenance.
    return (MarketResult if isinstance(snapshot, MarketSnapshot) else ResearchResult)(
        configuration_id=snapshot.configuration_id,
        source_revision=snapshot.source_revision,
        as_of=snapshot.as_of,
        sources=sources,
        interpretation=interpreted,
        calculation=calculate(interpreted, sources, snapshot),
    ).model_dump(mode="json")


def without_amountless_rows(raw):
    """Parse model JSON, dropping uncited evidence rows that state no salary (empty quote, no positive
    amount). The prompt says to omit such sources; they never shape the range, so they must not fail
    an otherwise valid interpretation. Cited rows are kept and still validated strictly."""
    try:
        data = json.loads(raw)
    except ValueError:
        return raw  # Let schema validation report the malformed JSON as before.
    if not isinstance(data, dict) or not isinstance(data.get("evidence"), list):
        return raw
    proposal = data.get("proposal") if isinstance(data.get("proposal"), dict) else {}
    cited = set(proposal.get("source_ids") or []) if isinstance(proposal.get("source_ids"), list) else set()

    def empty(row):
        if not isinstance(row, dict) or row.get("source_id") in cited:
            return False
        amounts = [row.get("minimum"), row.get("maximum")]
        no_amount = all(isinstance(v, (int, float)) and not isinstance(v, bool) and v <= 0 for v in amounts)
        return not str(row.get("quote") or "").strip() and no_amount

    kept = [row for row in data["evidence"] if not empty(row)]
    return raw if len(kept) == len(data["evidence"]) else json.dumps({**data, "evidence": kept})


def interpret(context, snapshot, sources, *, provider=None, tool_history=None):
    provider = provider or AlibabaProvider()
    role = {
        **snapshot.role,
        "experience_min": snapshot.experience_min,
        "experience_max": snapshot.experience_max,
        "currency": snapshot.currency,
        "period": snapshot.period,
        "required_sources": snapshot.min_sources,
    }
    messages = [
        {"role": "system", "content": prompts.SYSTEM_PROMPT},
        {
            "role": "user",
            "content": render_prompt(
                prompts.PROMPT,
                role=role,
                as_of=snapshot.as_of,
                sources=[s.model_dump() for s in sources],
                schema=Interpretation.model_json_schema(),
                example={
                    "proposal": {
                        "status": "insufficient_evidence",
                        "minimum": None,
                        "maximum": None,
                        "currency": snapshot.currency,
                        "period": snapshot.period,
                        "source_ids": [],
                        "rationale": "The excerpts provide **no supported comparable salary samples**.",
                    },
                    "evidence": [],
                    "summary": "**Insufficient evidence** to propose a salary range. The supplied excerpts contain **no comparable base-pay figures**.",
                    "limitations": [
                        "The available excerpts do not establish comparable base pay."
                    ],
                },
            ),
        },
    ]
    # Complete the native assistant tool-call / ToolMessage exchange before interpretation.
    if tool_history:
        messages = [messages[0], *tool_history[1:], messages[1]]
    recorder = getattr(context, "llm_recorder", None)
    context.check()
    identifier = (
        recorder.start(
            snapshot, 2, None, agent_name="salary_research", purpose="generation"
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
        result = validate_evidence(
            Interpretation.model_validate_json(without_amountless_rows(raw)), sources, snapshot
        )
        observed.finish("completed", "passed")
        return result
    except (ValidationError, ValueError, ProviderError) as error:
        invalid = (
            not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        )
        details = feedback(error)
        observed.finish(
            "completed" if invalid else "failed",
            "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code,
            validation_errors=details if invalid else None,
        )
        if not invalid:
            raise
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
