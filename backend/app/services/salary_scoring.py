"""Deterministic evidence checks and transparent base-pay aggregation. No FX estimates."""
import re
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from urllib.parse import urlsplit

def flat(value): return " ".join(value.split())

def validate_evidence(interpretation, sources):
    allowed={s.source_id:s for s in sources}; used=set()
    for item in interpretation.evidence:
        if item.source_id not in allowed: raise ValueError("unknown_salary_source")
        if item.source_id in used: raise ValueError("duplicate_salary_source")
        used.add(item.source_id)
        if flat(item.quote) not in flat(allowed[item.source_id].excerpt): raise ValueError("salary_quote_not_found")
        # Numbers must actually occur, rather than be inferred or converted by the model.
        numeric={Decimal(v.replace(",","")) for v in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w.])",item.quote)}
        if item.minimum not in numeric or item.maximum not in numeric: raise ValueError("unsupported_salary_amount")
        quote=item.quote.lower()
        if item.currency.lower() not in quote and not (item.currency=="MYR" and re.search(r"\brm\s*\d",quote)):
            raise ValueError("unsupported_salary_currency")
        markers=("month","monthly","/mo","p.m.") if item.period=="month" else ("year","annual","annum","p.a.","/yr")
        if not any(marker in quote for marker in markers): raise ValueError("unsupported_salary_period")
        if item.basis=="base" and not any(marker in quote for marker in ("base","basic")):
            raise ValueError("unsupported_salary_basis")
    return interpretation

def calculate(interpretation, sources, snapshot):
    validate_evidence(interpretation,sources)
    allowed={s.source_id:s for s in sources}; rows=[]; seen_domains=set(); excluded=[]
    for item in interpretation.evidence:
        reason=None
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
    conflict=bool(enough and snapshot.internal_min is not None and (lower<snapshot.internal_min or upper>snapshot.internal_max))
    return {"status":"proposal" if enough else "insufficient_evidence", "minimum":lower,"maximum":upper,
        "currency":snapshot.currency,"period":snapshot.period,"basis":"base","sample_count":len(rows),
        "required_sources":snapshot.min_sources,"method":"median_of_comparable_range_endpoints",
        "included":rows,"excluded":excluded,"internal_band_conflict":conflict,
        "limitations":["Based on public search excerpts, not verified full-page content.",
            "At most one sample per publisher; no currency conversion or experience extrapolation.",
            "Missing publication dates mean source freshness cannot be established."]}
