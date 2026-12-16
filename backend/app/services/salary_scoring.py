"""Source/numeric integrity checks; semantic classifications belong to the LLM. No FX estimates."""
import re
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from urllib.parse import urlsplit

def flat(value):
    """Case-, whitespace- and dash-insensitive text for quote matching (en/em dashes, curly quotes)."""
    value=value.translate(str.maketrans({"\u2013":"-","\u2014":"-","\u2212":"-","\u2018":"'","\u2019":"'",
        "\u201c":'"',"\u201d":'"',"\u00a0":" "}))
    return " ".join(value.lower().split())

# Amounts such as "4,000", "RM4000", "4.5k" or "RM 3K" (letters may directly precede the digits).
AMOUNT=re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k)?(?![\d])",re.IGNORECASE)


def amounts(text):
    found=set()
    for number,thousand in AMOUNT.findall(text):
        try: value=Decimal(number.replace(",",""))
        except ArithmeticError: continue
        found.add(value*1000 if thousand else value)
    return found


def evidence_issue(item, source):
    """Why one extracted figure cannot enter the benchmark, or None. Issues exclude that figure
    only; they never discard the rest of the research. Checks use the cited source's own text."""
    if source is None: return "unknown_source"
    excerpt=flat(source.excerpt); quote=flat(item.quote)
    if quote not in excerpt: return "quote_not_in_source"
    if item.minimum>item.maximum: return "reversed_range"
    # Numbers must occur in the quoted text, rather than be inferred or converted by the model.
    numbers=amounts(quote)
    if item.minimum not in numbers or item.maximum not in numbers: return "amount_not_in_quote"
    # The LLM reads currency, pay period and compensation meaning from source context.
    # Keep the explicit unknown-period policy; never turn unknown into a monthly/yearly amount.
    if item.period == "unspecified": return "period_not_stated"
    return None


def validate_evidence(interpretation, sources, snapshot=None):
    """Validate the AI proposal without substituting a backend-generated range."""
    if snapshot is None:
        return interpretation  # Historical readers and evidence-only callers.
    proposal = interpretation.proposal
    if proposal is None:
        raise ValueError("missing_salary_proposal")
    if proposal.currency != snapshot.currency or proposal.period != snapshot.period:
        raise ValueError("proposal_unit_mismatch")
    # Citation problems (a cited row the model itself excluded, too few qualifying publishers) reject the
    # proposal, not the research: calculate() then returns no range, the issue and each rejected citation,
    # so staff keep the paid-for evidence and can apply nothing until a valid proposal exists.
    return interpretation


# Value-free codes explaining why a cited source could not support the proposal.
CITATION_REASONS = frozenset({"unknown_source", "quote_not_in_source", "reversed_range", "amount_not_in_quote",
    "period_not_stated", "duplicate_source", "not_comparable", "base_salary_not_explicit",
    "different_currency_no_fx", "nonpositive_salary", "duplicate_publisher", "cited_without_evidence"})


class ProposalSourceError(ValueError):
    """Proposal rejection carrying (citation index, reason code) pairs; never source text or amounts."""
    def __init__(self, code, rejected=()):
        super().__init__(code)
        self.rejected = list(rejected)


def rejected_citations(interpretation, checked):
    accepted = {row["source_id"] for row in checked["included"]}
    reasons = {}
    for item in checked["excluded"]:
        reasons.setdefault(item["source_id"], item["reason"])
    extracted = {item.source_id for item in interpretation.evidence}
    return [(index, "cited_without_evidence" if source_id not in extracted else reasons.get(source_id, "cited_without_evidence"))
            for index, source_id in enumerate(interpretation.proposal.source_ids) if source_id not in accepted][:10]

def calculate(interpretation, sources, snapshot):
    allowed={s.source_id:s for s in sources}; rows=[]; seen_domains=set(); excluded=[]; used=set()
    for item in interpretation.evidence:
        # A source may list several bands (junior, mid, senior); only one of its rows may count, so a row
        # excluded for its band does not block the same source's matching row.
        reason="duplicate_source" if item.source_id in used else evidence_issue(item,allowed.get(item.source_id))
        if reason:
            excluded.append({"source_id":item.source_id,"reason":reason}); continue
        domain=urlsplit(allowed[item.source_id].url).hostname.removeprefix("www.")
        if not item.comparable: reason="not_comparable"
        elif item.basis!="base": reason="base_salary_not_explicit"
        elif item.currency!=snapshot.currency: reason="different_currency_no_fx"
        elif item.minimum<=0: reason="nonpositive_salary"
        elif domain in seen_domains: reason="duplicate_publisher"
        if reason:
            excluded.append({"source_id":item.source_id,"reason":reason}); continue
        seen_domains.add(domain); used.add(item.source_id)
        factor=Decimal(1)
        if item.period!=snapshot.period: factor=Decimal(12) if snapshot.period=="year" else Decimal(1)/12
        rows.append({"source_id":item.source_id,"minimum":str((item.minimum*factor).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)),
                     "maximum":str((item.maximum*factor).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))})
    enough=len(rows)>=snapshot.min_sources
    lower=int(median([Decimal(r['minimum']) for r in rows]).quantize(Decimal(1),rounding=ROUND_HALF_UP)) if enough else None
    upper=int(median([Decimal(r['maximum']) for r in rows]).quantize(Decimal(1),rounding=ROUND_HALF_UP)) if enough else None
    proposal = interpretation.proposal
    accepted = {row["source_id"] for row in rows}
    issue = None
    if proposal is None:
        issue = "missing_salary_proposal"
    elif proposal.currency != snapshot.currency or proposal.period != snapshot.period:
        issue = "proposal_unit_mismatch"
    elif proposal.status == "proposal":
        if not set(proposal.source_ids).issubset(accepted):
            issue = "unsupported_proposal_source"
        elif len(proposal.source_ids) < snapshot.min_sources:
            issue = "insufficient_proposal_sources"
    valid = bool(proposal and proposal.status == "proposal" and enough and not issue)
    proposed_min = proposal.minimum if valid else None
    proposed_max = proposal.maximum if valid else None
    conflict=bool(valid and snapshot.internal_min is not None and
        (proposed_min < snapshot.internal_min or proposed_max > snapshot.internal_max))
    benchmark = {"minimum":lower,"maximum":upper,"method":"median_of_comparable_range_endpoints"}
    # Signed differences are informational; no arbitrary rejection threshold or silent correction.
    comparison = {"minimum_difference":str(proposed_min - lower),"maximum_difference":str(proposed_max - upper)} if valid and enough else None
    return {"status":"proposal" if valid else "insufficient_evidence",
        "minimum":float(proposed_min) if valid else None,"maximum":float(proposed_max) if valid else None,
        "proposal_issue":issue,
        "rejected_citations":[{"source_id":proposal.source_ids[index],"reason":reason}
            for index,reason in rejected_citations(interpretation,{"included":rows,"excluded":excluded})] if issue=="unsupported_proposal_source" else [],
        "benchmark":benchmark,"benchmark_comparison":comparison,
        "salary_reference": {"minimum":float(snapshot.internal_min),"maximum":float(snapshot.internal_max),
            "currency":snapshot.currency,"period":snapshot.period,"basis":snapshot.comparison_basis}
            if snapshot.internal_min is not None and snapshot.internal_max is not None else None,
        "currency":snapshot.currency,"period":snapshot.period,"basis":"base","sample_count":len(rows),
        "required_sources":snapshot.min_sources,"method":"llm_evidence_based_proposal",
        "included":rows,"excluded":excluded,"internal_band_conflict":conflict,
        "limitations":["Based on public search excerpts, not verified full-page content.",
            "At most one sample per publisher; no currency conversion or experience extrapolation.",
            "Missing publication dates mean source freshness cannot be established."]}
