"""Staff-set minimum years and CGPA, checked against resume facts by rules (no model call here).

Years are relevant years when the extraction judged each job against the vacancy, else all counted years.

These replace asking the candidate "Do you have at least N years / a CGPA of X?": the resume already says.
Each check is met, not_met or unknown. Unknown means the resume does not state it clearly; it is shown to
HR to confirm and is never treated as a fail. A not_met check is a flag for HR, never an automatic rejection.
"""
import re

from app.schemas.evidence import normal
from app.services import experience

# Counted years within half a year of the minimum still meet it: month-level dates are approximate.
YEARS_ALLOWANCE = 0.5
_SCALED = re.compile(r"(\d(?:\.\d{1,2})?)\s*(?:/|out of)\s*(\d(?:\.\d{1,2})?)", re.I)
_LABELLED = re.compile(r"\b(?:c?gpa|cpa|pngk)\b\s*[:=-]?\s*(\d\.\d{1,2})\b", re.I)


def _number(value):
    return f"{value:.2f}"


def parse_cgpa(text):
    """The grade on the 4.00 scale from "3.65/4.00", "3.65 out of 4" or "CGPA 3.65"; None otherwise.
    Other scales ("3.8/5.00") and unlabelled numbers are None, so HR confirms them instead."""
    value = normal(str(text or ""))
    if match := _SCALED.search(value):
        grade, scale = float(match.group(1)), float(match.group(2))
        return grade if scale == 4 and 0 <= grade <= 4 else None
    if match := _LABELLED.search(value):
        grade = float(match.group(1))
        return grade if 0 <= grade <= 4 else None
    return None


def _cited(fact, grade):
    """The grade's figure must appear in one of the fact's own quotations, not only in the model's field."""
    figure = re.search(r"\d(?:\.\d{1,2})?", grade)
    return bool(figure) and any(figure.group(0) in normal(str(c.get("quote") or "")) for c in fact.get("citations") or [])


def cgpa_check(facts, minimum):
    found = []
    for fact in facts:
        if fact.get("category") != "education":
            continue
        grade = str((fact.get("fields") or {}).get("grade") or "").strip()
        if grade and _cited(fact, grade) and (value := parse_cgpa(grade)) is not None:
            qualification = str((fact.get("fields") or {}).get("qualification") or "").strip()
            found.append((value, f"{grade[:40]}{f' ({qualification[:80]})' if qualification else ''}"))
    requirement = f"CGPA of at least {_number(minimum)} out of 4.00"
    if not found:
        return {"check": "cgpa", "requirement": requirement, "state": "unknown",
            "found": "No CGPA on the 4.00 scale is stated on the resume"}
    # Any qualification at or above the minimum meets it; every grade found is listed for HR.
    met = any(value >= minimum for value, _ in found)
    return {"check": "cgpa", "requirement": requirement, "state": "met" if met else "not_met",
        "found": "; ".join(text for _, text in found[:3])}


def years_check(facts, minimum, today=None, in_field=None):
    """Counted years against the minimum: years from jobs in the vacancy's field (its discipline, not only its
    specialisation) when each job was judged (in_field[i] for the i-th employment fact), else all counted years."""
    employment = [f.get("fields") or {} for f in facts if f.get("category") == "employment"]
    total = experience.counted_years(employment, today)
    judged = experience.field_years(employment, in_field, today)
    years = judged if judged is not None else total
    requirement = f"At least {minimum} {'year' if minimum == 1 else 'years'} of professional experience"
    if years is None:
        return {"check": "experience", "requirement": requirement, "state": "unknown",
            "found": "No clearly dated jobs on the resume"}
    state = "met" if years + YEARS_ALLOWANCE >= minimum else "not_met"
    note = " (within half a year)" if state == "met" and years < minimum else ""
    unit = "year" if years == 1 else "years"
    found = f"{years:g} {unit} in the role's field, of {total:g} counted" if judged is not None else f"{years:g} counted {unit}"
    return {"check": "experience", "requirement": requirement, "state": state, "found": f"{found}{note}"}


def checks(facts, min_experience_years, min_cgpa, today=None, in_field=None):
    """Checks for the minimums staff set on the vacancy; an empty list when neither is set."""
    found = []
    if min_experience_years:
        found.append(years_check(facts, min_experience_years, today, in_field))
    if min_cgpa:
        found.append(cgpa_check(facts, float(min_cgpa)))
    return found
