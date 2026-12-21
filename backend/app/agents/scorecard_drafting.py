"""Alibaba adapter and bounded, schema-validated scorecard drafting.

No database transactions, tools, candidate data or approval authority here.
JSON Object mode is deliberately portable; Pydantic performs strict domain checks.
"""

import json
from decimal import Decimal, InvalidOperation
from pydantic import ValidationError
from app.core.config import get_settings
from app.schemas.scorecard import GenerationResult, Proposal, ExternalProposal
from app.prompts.scorecard_drafting import PROMPT, system_prompt, synthetic_example
from app.prompts.rendering import render_prompt


from app.agents.model_client import (
    AlibabaProvider as SharedAlibabaProvider,
    ProviderError,
    CallContext,
    configured,
    valid_endpoint,
)


# The scorecard's whole-proposal checks (app.schemas.scorecard / vacancy) raise these fixed messages; each
# becomes a value-free code staff see as a plain reason. Messages never reach the database.
CHECKS = {
    "Weights must total exactly 100": "weights_not_100",
    "All rule and criterion names must be unique": "duplicate_name",
    "Each criterion needs a description and all anchors 0–4": "missing_anchor",
    "Rating anchors must be unique": "duplicate_anchor",
    "Review notes must be nonempty and at most 2000 characters": "invalid_review_note",
}


def rejection(error, raw):
    """Which scorecard rule a reply broke and where, as value-free codes and field paths (no text)."""
    found = []
    for item in error.errors(include_input=False, include_context=False, include_url=False)[:20]:
        if item["type"] != "value_error":
            found.append({"type": item["type"], "path": list(item["loc"])})
            continue
        code = next((code for message, code in CHECKS.items() if message in item["msg"]), "value_error")
        found.extend(locate(code, raw, list(item["loc"])))
    return found


def locate(code, raw, path):
    """Point a whole-proposal failure at the level or criterion it concerns, read from the raw reply."""
    try:
        reply = json.loads(raw)
        criteria = [c for c in reply.get("criteria") or [] if isinstance(c, dict)]
    except (ValueError, AttributeError):
        return [{"type": code, "path": path}]
    level = lambda c: c.get("level") if isinstance(c.get("level"), str) else ""
    if code == "weights_not_100":
        totals = {}
        for c in criteria:
            try:
                totals[level(c)] = totals.get(level(c), Decimal(0)) + Decimal(str(c.get("weight")))
            except (InvalidOperation, ValueError):
                pass
        off = [lvl for lvl, total in totals.items() if total != 100]
        return [{"type": code, "path": ["criteria", *([lvl] if lvl else [])]} for lvl in off] or [{"type": code, "path": ["criteria"]}]
    if code == "duplicate_name":
        seen, hits = set(), []
        for index, c in enumerate(criteria):
            key = (level(c), str(c.get("name", "")).casefold())
            if key in seen:
                hits.append({"type": code, "path": ["criteria", index, "name"]})
            seen.add(key)
        return hits or [{"type": code, "path": ["criteria"]}]
    if code in {"missing_anchor", "duplicate_anchor"}:
        hits = []
        for index, c in enumerate(criteria):
            ratings = [a.get("rating") for a in c.get("anchors") or [] if isinstance(a, dict)]
            if not c.get("description") or sorted(ratings) != [0, 1, 2, 3, 4]:
                hits.append({"type": code, "path": ["criteria", index, "anchors"]})
        return hits[:10] or [{"type": code, "path": path or ["criteria"]}]
    return [{"type": code, "path": path}]


class AlibabaProvider(SharedAlibabaProvider):
    """Compatibility adapter preserves scorecard-local settings injection."""

    def __init__(self, settings=None, *, transport=None):
        super().__init__(settings or get_settings(), transport=transport)


def draft(context, snapshot, *, provider=None):
    provider = provider or AlibabaProvider()
    # Salary is advertised pay, not scorecard evidence; keep it out of the scorecard prompt.
    proposal_schema = ExternalProposal if snapshot.is_external else Proposal
    levels = [band.level for band in snapshot.brief.levels]
    content = render_prompt(
        PROMPT,
        brief=snapshot.brief.model_dump(
            exclude={**dict.fromkeys(("salary_min", "salary_max", "salary_currency", "salary_period", "posted_title", "ad_url"), True),
                     "levels": {"__all__": {"salary_min", "salary_max"}}}
        ),
        revision_request=snapshot.instruction,
        previous_proposal=(
            snapshot.previous_proposal.model_dump(mode="json")
            if snapshot.previous_proposal
            else None
        ),
        output_schema=proposal_schema.model_json_schema(),
        synthetic_example={**synthetic_example(levels), **({"mandatory_rules": []} if snapshot.is_external else {})},
    )
    messages = [
        {"role": "system", "content": system_prompt(is_external=snapshot.is_external, multi_level=bool(levels))},
        {"role": "user", "content": content},
    ]
    recorder = getattr(context, "llm_recorder", None)

    expected = sorted(levels or [""])
    parent = None
    # One repair call, only when a multi-level reply leaves out a level (models sometimes stop after the
    # first level). Every other validation failure fails the job as before.
    for number in (1, 2):
        context.check()
        identifier = recorder.start(snapshot, number, parent, **({"purpose": "revision"} if parent else {})) if recorder else None
        observed = CallContext(context, recorder, identifier)
        try:
            raw = provider.generate(snapshot, messages, observed)
            observed.record_response({})
            context.check()
            proposal = proposal_schema.model_validate_json(raw)
            # Exactly one scorecard per vacancy level (or one unlabelled scorecard for a single level).
            got = proposal.levels()
            if sorted(got) != expected:
                observed.finish("completed", "failed", "invalid_model_output", validation_errors=[{"type": "level_mismatch"}])
                if number == 2 or not levels:
                    raise ProviderError("invalid_model_output")
                missing = [level for level in levels if level not in got]
                messages = [*messages, {"role": "assistant", "content": raw}, {"role": "user", "content":
                    f"Your reply has scorecards for {', '.join(got) or 'no level'}, but this vacancy has the levels "
                    f"{', '.join(levels)}. Missing: {', '.join(missing) or 'none'}; criteria must use only these levels. "
                    "Return the complete JSON again with one full scorecard for every level, each level's weights "
                    "totalling exactly 100, and the same mandatory_rules."}]
                parent = identifier
                continue
            observed.finish("completed", "passed")
            return GenerationResult(
                proposal=proposal,
                provider=snapshot.provider,
                model=snapshot.model,
                source_revision=snapshot.source_revision,
                configuration_id=snapshot.configuration_id,
                model_calls=number,
            ).model_dump(mode="json")
        except (ValidationError, ProviderError) as error:
            invalid = (
                isinstance(error, ValidationError) or error.code == "invalid_model_output"
            )
            observed.finish(
                "completed" if invalid else "failed",
                "failed" if invalid else "not_run",
                "invalid_model_output" if invalid else error.code,
                # Record which rule the reply broke and where, so staff see the reason, not only "invalid".
                **({"validation_errors": rejection(error, raw)} if isinstance(error, ValidationError) else {}),
            )
            if isinstance(error, ProviderError) and error.code != "invalid_model_output":
                raise
            raise ProviderError("invalid_model_output") from None
        except BaseException:
            observed.finish("interrupted", "not_run", "call_interrupted")
            raise
