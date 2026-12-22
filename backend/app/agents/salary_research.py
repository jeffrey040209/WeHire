"""Salary Research Agent uses an allowlisted research tool before interpreting its evidence."""

import json
import re
from pydantic import ValidationError
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langsmith import tracing_context
from app.tools.tavily_search import SearchArguments
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError, retry_once
from app.prompts import salary_research as prompts
from app.prompts.rendering import render_prompt
from app.services import salary as salary_service
from app.schemas.salary import (
    Interpretation,
    MarketResult,
    MarketSnapshot,
    ResearchResult,
    PublicSource,
    SalaryEvidence,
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


_PERIODS = {"month": "month", "monthly": "month", "per_month": "month", "mo": "month", "year": "year", "yearly": "year",
    "annual": "year", "annually": "year", "per_year": "year", "per_annum": "year", "pa": "year"}
_BASES = {"base": "base", "basic": "base", "base_salary": "base", "total": "total", "total_compensation": "total"}


def _amount(value):
    """4000, "4000", "RM4,000" or "4,000.50" as a number; None when no single amount can be read."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        digits = re.sub(r"[^0-9.]", "", value.replace(",", ""))
        try:
            return float(digits) if digits.count(".") <= 1 and digits not in ("", ".") else None
        except ValueError:
            return None
    return None


def _clip(value, limit=2000):
    return value.strip()[: limit - 1] + "…" if isinstance(value, str) and len(value.strip()) > limit else value


def tidy_interpretation(raw, snapshot=None):
    """Read a salary interpretation row by row instead of failing it whole. Uncited rows that state no salary
    are dropped (the prompt says to omit them); amounts written as text are read as numbers; a period, basis or
    currency in another spelling is normalised, and an unknown one is "unspecified" (excluded, never guessed);
    a row that still does not fit is dropped. The proposal keeps its sources once; a proposal without a usable
    range, in another currency or period than asked, or missing, becomes insufficient evidence. calculate()
    still checks every quote, amount and publisher before any figure shapes a range."""
    try:
        data = json.loads(raw)
    except ValueError:
        return raw  # Let schema validation report the malformed JSON.
    if not isinstance(data, dict):
        return raw
    proposal = data.get("proposal") if isinstance(data.get("proposal"), dict) else None
    cited = set(proposal.get("source_ids") or []) if proposal and isinstance(proposal.get("source_ids"), list) else set()
    rows = []
    for row in data.get("evidence") if isinstance(data.get("evidence"), list) else []:
        if not isinstance(row, dict):
            continue
        amounts = [_amount(row.get("minimum")), _amount(row.get("maximum"))]
        quote = str(row.get("quote") or "").strip()
        if row.get("source_id") not in cited and not quote and all(a is None or a <= 0 for a in amounts):
            continue
        period = re.sub(r"[\s\-/]+", "_", str(row.get("period") or "").strip().lower())
        basis = re.sub(r"[\s\-/]+", "_", str(row.get("basis") or "").strip().lower())
        tidy = {"source_id": str(row.get("source_id") or ""), "minimum": amounts[0], "maximum": amounts[1],
            "currency": str(row.get("currency") or "").strip().upper(), "period": _PERIODS.get(period, "unspecified"),
            "basis": _BASES.get(basis, "unspecified"), "comparable": bool(row.get("comparable")),
            "reason": _clip(row.get("reason")) or "Not stated.", "quote": _clip(quote) or "Not stated."}
        try:
            SalaryEvidence.model_validate(tidy)
        except ValueError:
            continue
        rows.append(tidy)
    data["evidence"] = rows[:15]
    data["limitations"] = [_clip(item) for item in data.get("limitations") or [] if isinstance(item, str) and item.strip()][:15]
    data["summary"] = _clip(data.get("summary")) if isinstance(data.get("summary"), str) and data["summary"].strip() else "No summary was given."
    if snapshot is not None:
        proposal = proposal or {}
        ids = [i for i in dict.fromkeys(proposal.get("source_ids") or []) if isinstance(i, str)][:15]
        low, high = _amount(proposal.get("minimum")), _amount(proposal.get("maximum"))
        currency = str(proposal.get("currency") or "").strip().upper()
        period = _PERIODS.get(re.sub(r"[\s\-/]+", "_", str(proposal.get("period") or "").strip().lower()), "")
        usable = (proposal.get("status") == "proposal" and low is not None and high is not None and 0 < low <= high
            and ids and currency == snapshot.currency and period == snapshot.period)
        data["proposal"] = {"status": "proposal" if usable else "insufficient_evidence",
            "minimum": low if usable else None, "maximum": high if usable else None,
            "currency": snapshot.currency, "period": snapshot.period, "source_ids": ids,
            "rationale": _clip(proposal.get("rationale")) or "The sources do not support a range for this role."}
    return json.dumps(data)


# Older name kept for callers and tests.
def without_amountless_rows(raw):
    return tidy_interpretation(raw)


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
            ),
        },
    ]
    # Complete the native assistant tool-call / ToolMessage exchange before interpretation.
    if tool_history:
        messages = [messages[0], *tool_history[1:], messages[1]]
    def parse(raw):
        return validate_evidence(Interpretation.model_validate_json(tidy_interpretation(raw, snapshot)), sources, snapshot)

    result, _ = retry_once(context, snapshot, messages, parse, provider=provider, agent_name="salary_research",
        purpose="generation", feedback=feedback, log=lambda number, issues: None, first_call=2)
    return result
