"""Years of experience from extracted employment, and the level they place a candidate in.

The extraction model reads each job's type and its start and end month from any wording or language
("Latihan Industri", "Ogos 2022 - kini"), and a relevance step judges which jobs relate to the vacancy.
This module only does the arithmetic, so the same resume always gives the same years and level:
- Counted: jobs and internships with a clear start month and a clear end month (or "present").
  Overlapping periods count once. Not counted: project work, education, and jobs with missing or
  year-only dates.
- Each job is judged twice. Field years count the jobs in the vacancy's discipline (e.g. any software or IT
  work for an AI role); the minimum-years check uses them. Relevant years count only the jobs in its
  specialisation (e.g. AI or automation work); they place the level. Both need the judgment to exist.
- Older extractions have no model-read type or months: the English word lists below read them instead,
  until the resume is extracted again.
"""
import re
from datetime import date

from app.core.security import now

# Fallback for older extractions only (no employment_type / start_month / end_month keys).
MONTHS = {name: number for number, names in enumerate([
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",), ("jun", "june"),
    ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"),
    ("nov", "november"), ("dec", "december")], start=1) for name in names}
ONGOING = {"present", "current", "currently", "now", "today", "ongoing", "to date", "till date", "until now"}
INTERNSHIP = re.compile(r"\b(intern|interns|internship|industrial training|practicum|trainee programme)\b", re.I)


def month_index(text):
    """Months since year 0 for "Jan 2023", "January 2023", "01/2023", "2023-01" or "2023-01-15"; None otherwise."""
    value = " ".join(str(text or "").casefold().replace(",", " ").replace(".", " ").split())
    if match := re.fullmatch(r"([a-z]+) (\d{4})", value):
        month, year = MONTHS.get(match.group(1)), int(match.group(2))
    elif match := re.fullmatch(r"(\d{1,2})\s*[/-]\s*(\d{4})", value):
        month, year = int(match.group(1)), int(match.group(2))
    elif match := re.fullmatch(r"(\d{4})\s*[/-]\s*(\d{1,2})(?:\s*[/-]\s*\d{1,2})?", value):
        year, month = int(match.group(1)), int(match.group(2))
    else:
        return None
    if not month or not 1 <= month <= 12 or not 1950 <= year <= 2100:
        return None
    return year * 12 + month - 1


def _start(fields):
    """The model-read start month ("2022-08") when there is one, else the date text read by the old rules."""
    return month_index(fields.get("start_month") or fields.get("start_date"))


def _end(fields, current):
    if month := fields.get("end_month"):
        return current if month == "present" else month_index(month)
    text = " ".join(str(fields.get("end_date") or "").casefold().split())
    return current if text in ONGOING else month_index(text)


def _months(fields, current):
    """The months a job covers, both ends included ("Jan 2023 - Apr 2023" is four); None without clear dates."""
    start, end = _start(fields), _end(fields, current)
    if start is None or end is None or end < start or start > current:
        return None
    return range(start, min(end, current) + 1)


def is_internship(fields):
    """The model's employment_type when the extraction has one; older extractions use the word list."""
    if "employment_type" in fields:
        return fields["employment_type"] == "internship"
    title, employer = (str(fields.get(key) or "") for key in ("title", "employer"))
    return bool(INTERNSHIP.search(f"{title} {employer}"))


def _current(today):
    today = today or now().date()
    return today.year * 12 + today.month - 1


def counted_years(employment, today: date | None = None):
    """Counted years (one decimal) from employment facts' fields, internships included, or None when no job
    has clear dates."""
    current = _current(today)
    months = set()
    for fields in employment:
        months.update(_months(fields, current) or ())
    if not months:
        return None
    return round(len(months) / 12, 1)


def relevant_years(employment, relevant, today: date | None = None):
    """Counted years from the jobs judged relevant (relevant[i] for employment[i]); None without a judgment
    or when no job has clear dates. 0.0 when dated jobs exist but none is relevant."""
    if relevant is None or len(relevant) != len(employment) or counted_years(employment, today) is None:
        return None
    return counted_years([fields for fields, keep in zip(employment, relevant) if keep], today) or 0.0


def field_years(employment, in_field, today: date | None = None):
    """Counted years from the jobs judged in the vacancy's field (in_field[i] for employment[i]); checked
    against the minimum years. Same rules as relevant_years."""
    return relevant_years(employment, in_field, today)


def _period(fields):
    return f"{str(fields.get('start_date') or '').strip()} – {str(fields.get('end_date') or '').strip()}"[:60]


def internships(employment, today: date | None = None):
    """Dated internships within the counted years, for staff to see: title, employer, period and months."""
    current = _current(today)
    found = []
    for fields in employment:
        title, employer = (str(fields.get(key) or "").strip() for key in ("title", "employer"))
        if not is_internship(fields) or not (months := _months(fields, current)):
            continue
        found.append({"title": title[:200], "employer": employer[:200], "months": len(months), "period": _period(fields)})
    return found[:10]


def jobs(employment, relevance, today: date | None = None):
    """Each job with its counted months and both judgments, for staff to see; [] without a judgment.
    relevance holds {"in_field", "relevant", "reason"} per job, in employment order (older judgments have no
    in_field: a relevant job is in the field, others are read as not)."""
    if relevance is None or len(relevance) != len(employment):
        return []
    current = _current(today)
    found = []
    for fields, judged in zip(employment, relevance):
        months = _months(fields, current)
        found.append({"title": str(fields.get("title") or "").strip()[:200], "employer": str(fields.get("employer") or "").strip()[:200],
            "period": _period(fields), "months": len(months) if months else None, "internship": is_internship(fields),
            "in_field": bool(judged.get("in_field", judged["relevant"]) or judged["relevant"]),
            "relevant": bool(judged["relevant"]), "reason": str(judged["reason"])[:300]})
    return found[:30]


def place(levels, years):
    """The level whose range holds these years. Below the first range, or unknown years, is the first level."""
    if not levels:
        return ""
    value = years or 0
    for band in levels:
        top = band.get("max_years")
        if value >= band["min_years"] and (top is None or value < top):
            return band["level"]
    return levels[0]["level"] if value < levels[0]["min_years"] else levels[-1]["level"]


def band(levels, level):
    return next((item for item in levels or [] if item["level"] == level), None)


def range_text(item):
    """"under 3 years", "3 to under 7 years" or "3 years and above"."""
    low, high = item["min_years"], item.get("max_years")
    if high is None:
        return f"{low} years and above"
    return f"under {high} years" if low == 0 else f"{low} to under {high} years"
