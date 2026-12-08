"""Deterministic evidence checks and transparent base-pay aggregation. No FX estimates."""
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
PERIOD={
    "month":re.compile(r"per\s+(?:month|mth|mo)\b|\ba\s+month\b|/\s*(?:month|mth|mo|m)\b|\bmonthly\b|\bmths?\b"
        r"|\bp\.?\s?m\.?(?![a-z])|per\s+mensem|\bsebulan\b|\bbulanan\b|\bmonth\b(?!s?\s*(?:contract|internship|project|probation))"),
    "year":re.compile(r"per\s+(?:year|yr|annum)\b|\ba\s+year\b|/\s*(?:year|yr|y|annum)\b|\byearly\b|\bannual(?:ly)?\b"
        r"|\bannum\b|\bp\.?\s?a\.?(?![a-z])|\bsetahun\b|\btahunan\b"),
}
CURRENCY_MARKERS={"MYR":(r"\bmyr\b",r"\brm\s*\d",r"\bringgit\b"),"USD":(r"\busd\b",r"us\$",r"\$\s*\d"),
    "SGD":(r"\bsgd\b",r"s\$"),"EUR":(r"\beur\b","\u20ac"),"GBP":(r"\bgbp\b","\u00a3"),
    "AUD":(r"\baud\b",r"a\$"),"INR":(r"\binr\b","\u20b9",r"\brs\.?\s*\d"),"IDR":(r"\bidr\b",r"\brp\.?\s*\d"),
    "PHP":(r"\bphp\b","\u20b1"),"THB":(r"\bthb\b","\u0e3f")}
TOTAL_PAY=re.compile(r"total\s+(?:pay|compensation|cash|package)|\bbonus|\bcommission|\bote\b|\bctc\b|\bpackage\b|\bincl(?:uding|\.)?\s+(?:bonus|allowance)")
BASE_PAY=re.compile(r"\bbase\b|\bbasic\b|\bsalary\b|\bsalaries\b|\bgaji\b|\bpay\s+range\b|\bmonthly\s+pay\b")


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
    excerpt=flat(source.excerpt); context=flat((source.title or "")+" "+source.excerpt); quote=flat(item.quote)
    if quote not in excerpt: return "quote_not_in_source"
    if item.minimum>item.maximum: return "reversed_range"
    # Numbers must occur in the quoted text, rather than be inferred or converted by the model.
    numbers=amounts(quote)
    if item.minimum not in numbers or item.maximum not in numbers: return "amount_not_in_quote"
    markers=CURRENCY_MARKERS.get(item.currency,(r"\b"+item.currency.lower()+r"\b",))
    if not any(re.search(marker,context) for marker in markers): return "currency_not_stated"
    if item.period=="unspecified" or not PERIOD[item.period].search(context): return "period_not_stated"
    other="year" if item.period=="month" else "month"
    if PERIOD[other].search(quote) and not PERIOD[item.period].search(quote): return "period_not_stated"
    if item.basis=="base" and (not BASE_PAY.search(context) or (TOTAL_PAY.search(quote) and "base" not in quote and "basic" not in quote)):
        return "base_salary_not_explicit"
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
    if proposal.status == "proposal":
        checked = calculate(interpretation, sources, snapshot)
        if checked["proposal_issue"]:
            raise ValueError(checked["proposal_issue"])
    return interpretation

def calculate(interpretation, sources, snapshot):
    allowed={s.source_id:s for s in sources}; rows=[]; seen_domains=set(); excluded=[]; used=set()
    for item in interpretation.evidence:
        reason="duplicate_source" if item.source_id in used else evidence_issue(item,allowed.get(item.source_id))
        used.add(item.source_id)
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
        seen_domains.add(domain)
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
        "proposal_issue":issue,"benchmark":benchmark,"benchmark_comparison":comparison,
        "currency":snapshot.currency,"period":snapshot.period,"basis":"base","sample_count":len(rows),
        "required_sources":snapshot.min_sources,"method":"llm_evidence_based_proposal",
        "included":rows,"excluded":excluded,"internal_band_conflict":conflict,
        "limitations":["Based on public search excerpts, not verified full-page content.",
            "At most one sample per publisher; no currency conversion or experience extrapolation.",
            "Missing publication dates mean source freshness cannot be established."]}
