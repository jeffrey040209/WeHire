"""Deterministic cross-check of candidate-declared experience against resume employment dates.

Flags only clear shortfalls: resume months below half the role's minimum (hiring managers accept
similar experience, e.g. 0.5 years for a 1 year minimum). Unclear or missing dates never flag.
"""
import copy
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from app.crud import documents as documents_store, evidence as evidence_store

TOLERANCE = 0.5
REASON = "resume_experience_below_declared"
MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
PRESENT = {"present", "current", "currently", "now", "ongoing", "today", "to date", "till date"}


def today():
    return datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()


def parse(value, *, end=False, now=None):
    """Return (year, month) or None. Year-only starts in Jan and ends in Dec."""
    if not value:
        return None
    text = " ".join(str(value).casefold().replace(",", " ").replace(".", " ").split())
    if text in PRESENT:
        now = now or today()
        return now.year, now.month
    if m := re.fullmatch(r"(\d{4})[-/](\d{1,2})(?:[-/]\d{1,2})?", text):
        year, month = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"(\d{1,2})[-/](\d{4})", text):
        year, month = int(m[2]), int(m[1])
    elif m := re.fullmatch(r"([a-z]+)\s+(\d{4})", text):
        month = MONTHS.get(m[1][:3])
        if month is None:
            return None
        year = int(m[2])
    elif m := re.fullmatch(r"(\d{4})", text):
        year, month = int(m[1]), 12 if end else 1
    else:
        return None
    return (year, month) if 1950 <= year <= 2100 and 1 <= month <= 12 else None


def resume_months(periods, *, now=None):
    """Merged inclusive months across employment periods, or None if any start is unclear."""
    now = now or today()
    spans = []
    for start_text, end_text in periods:
        start = parse(start_text, now=now)
        end = parse(end_text, end=True, now=now) if end_text else (now.year, now.month)
        if start is None or end is None:
            return None
        a, b = start[0] * 12 + start[1] - 1, end[0] * 12 + end[1] - 1
        if b < a:
            return None
        spans.append((a, b))
    total, last = 0, None
    for a, b in sorted(spans):
        if last is not None and a <= last:
            if b > last:
                total += b - last
                last = b
            continue
        total += b - a + 1
        last = b
    return total


def assess(min_years, periods, *, now=None):
    """Return a detail dict when the resume clearly shows less than the tolerated minimum.
    periods=None means no completed extraction (never flag); [] means no employment listed."""
    if not min_years or periods is None:
        return None
    months = resume_months(periods, now=now)
    accepted = round(min_years * 12 * TOLERANCE)
    if months is None or months >= accepted:
        return None
    return {"required_years": min_years, "resume_months": months, "accepted_minimum_months": accepted}


def employment_periods(db, application_id):
    files = [f for f in documents_store.versions(db, application_id) if getattr(f, "deleted_at", None) is None]
    if not files:
        return None
    run = next((r for r in evidence_store.runs(db, files[0].id)
                if r.deleted_at is None and not r.superseded_at_completion), None)
    if run is None:
        return None
    return [(f.fields.get("start_date"), f.fields.get("end_date"))
            for f in evidence_store.facts(db, run.id)
            if f.category == "employment" and f.deleted_at is None]


def is_experience_rule(rule):
    return "experience" in f"{rule.get('name', '')} {rule.get('requirement', '')}".casefold()


def apply(db, application_id, config, result):
    """Downgrade candidate-confirmed experience rules to unknown when resume dates disagree.

    Returns the original result untouched unless a shortfall is found, so unflagged
    recommendations never become outdated.
    """
    rules = [r for r in result.get("rules", []) if r["state"] == "met" and is_experience_rule(r)]
    if not rules or config is None:
        return result
    periods = employment_periods(db, application_id)
    detail = assess(getattr(config, "min_experience_years", None), periods)
    if detail is None:
        return result
    checked = copy.deepcopy(result)
    for rule in checked["rules"]:
        if rule["state"] == "met" and is_experience_rule(rule):
            rule.update(state="unknown", reason=REASON, resume_check=detail)
    counts = Counter(r["state"] for r in checked["rules"])
    checked["counts"] = {k: counts[k] for k in ("met", "not_met", "unknown")}
    if checked["state"] == "met":
        checked["state"] = "unknown"
    return checked
