"""Alibaba adapter and bounded, schema-validated scorecard drafting.

No database transactions, tools, candidate data or approval authority here.
JSON Object mode is deliberately portable; Pydantic performs strict domain checks.
"""

import json
from decimal import Decimal, InvalidOperation
from pydantic import ValidationError
from app.core.config import get_settings
from app.schemas.scorecard import GenerationResult, Proposal, ExternalProposal
from app.prompts.scorecard_drafting import PROMPT, system_prompt
from app.prompts.rendering import render_prompt


from app.agents.model_client import (
    AlibabaProvider as SharedAlibabaProvider,
    ProviderError,
    CallContext,
    ReplyRejected,
    configured,
    retry_once,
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


def tidy_reply(raw, external):
    """Settle small slips in a scorecard reply before validation, never its meaning: weights with more than two
    decimals are rounded, a level whose weights total 95-105 has the difference put on its heaviest criterion
    (staff review every weight before approval), blank review notes are dropped, and an external scorecard's
    mandatory rules (it has none) are ignored. Anything else is left for validation and the one retry."""
    try:
        data = json.loads(raw)
    except ValueError:
        return raw
    if not isinstance(data, dict) or not isinstance(data.get("criteria"), list):
        return raw
    criteria = [c for c in data["criteria"] if isinstance(c, dict)]
    levels = {}
    for c in criteria:
        try:
            c["weight"] = str(Decimal(str(c.get("weight"))).quantize(Decimal("0.01")))
        except (InvalidOperation, ValueError):
            return raw
        levels.setdefault(c.get("level") if isinstance(c.get("level"), str) else "", []).append(c)
    for group in levels.values():
        gap = Decimal(100) - sum(Decimal(c["weight"]) for c in group)
        heaviest = max(group, key=lambda c: Decimal(c["weight"]))
        if gap and abs(gap) <= 5 and Decimal(heaviest["weight"]) + gap > 0:
            heaviest["weight"] = str(Decimal(heaviest["weight"]) + gap)
    for name in ("assumptions", "unsupported_requirements"):
        data[name] = [n.strip()[:2000] for n in data.get(name) or [] if isinstance(n, str) and n.strip()][:30]
    data.setdefault("missing_evidence_policy", "clarify_then_manual_review")
    if external:
        data["mandatory_rules"] = []
    return json.dumps(data)


def project_passages(passages):
    """Knowledge Base passages as prompt data: the text and which file it came from, nothing else."""
    return [{"file": row.get("filename") or "", "text": row["text"]} for row in passages]


def draft(context, snapshot, *, passages=(), provider=None):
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
        project_passages=project_passages(passages),
        revision_request=snapshot.instruction,
        previous_proposal=(
            snapshot.previous_proposal.model_dump(mode="json")
            if snapshot.previous_proposal
            else None
        ),
        output_schema=proposal_schema.model_json_schema(),
    )
    messages = [
        {"role": "system", "content": system_prompt(is_external=snapshot.is_external, multi_level=bool(levels))},
        {"role": "user", "content": content},
    ]
    expected = sorted(levels or [""])

    def parse(raw):
        raw = tidy_reply(raw, snapshot.is_external)
        try:
            proposal = proposal_schema.model_validate_json(raw)
        except ValidationError as error:
            # Which rule the reply broke and where, so staff and the retry see the reason, not only "invalid".
            raise ReplyRejected(rejection(error, raw)) from None
        # Exactly one scorecard per vacancy level (or one unlabelled scorecard for a single level).
        got = proposal.levels()
        if sorted(got) != expected:
            missing = [level for level in levels if level not in got]
            raise ReplyRejected([{"type": "level_mismatch"}], (
                f"Your reply has scorecards for {', '.join(got) or 'no level'}, but this vacancy has the levels "
                f"{', '.join(levels)}. Missing: {', '.join(missing) or 'none'}; criteria must use only these levels. "
                "Return the complete JSON again with one full scorecard for every level, each level's weights "
                "totalling exactly 100, and the same mandatory_rules.") if levels else
                "This vacancy has one level: leave every criterion's level empty.")
        return proposal

    proposal, calls = retry_once(context, snapshot, messages, parse, provider=provider, agent_name="scorecard_drafting",
        purpose=None, feedback=lambda error: [{"type": "invalid_model_output"}], log=lambda number, issues: None)
    return GenerationResult(
        proposal=proposal,
        provider=snapshot.provider,
        model=snapshot.model,
        source_revision=snapshot.source_revision,
        configuration_id=snapshot.configuration_id,
        model_calls=calls,
    ).model_dump(mode="json")
