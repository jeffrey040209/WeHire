from datetime import date

from app.schemas.evidence import Education, Employment
from app.services import resume_checks

TODAY = date(2026, 12, 1)


def job(start, end):
    return {"category": "employment", "fields": {"title": "Engineer", "start_date": start, "end_date": end}, "citations": []}


def school(grade, quote=None, qualification="BSc Computer Science"):
    return {"category": "education", "fields": {"qualification": qualification, "grade": grade},
        "citations": [{"quote": quote if quote is not None else f"{qualification}, CGPA {grade}"}]}


def test_no_minimums_means_no_checks():
    assert resume_checks.checks([job("Jan 2020", "Present")], None, None) == []
    assert resume_checks.checks([job("Jan 2020", "Present")], 0, 0) == []


def test_years_use_counted_years_with_half_year_allowance():
    two = resume_checks.checks([job("Jan 2024", "Dec 2025")], 2, None, TODAY)[0]
    assert two["state"] == "met" and two["found"] == "2 counted years"
    close = resume_checks.checks([job("Jul 2024", "Dec 2025")], 2, None, TODAY)[0]
    assert close["state"] == "met" and "within half a year" in close["found"]
    short = resume_checks.checks([job("Jan 2025", "Dec 2025")], 2, None, TODAY)[0]
    assert short["state"] == "not_met" and short["found"] == "1 counted year"
    assert short["requirement"] == "At least 2 years of professional experience"


def test_undated_jobs_are_unknown_never_a_fail():
    check = resume_checks.checks([job("2020", "2023")], 2, None, TODAY)[0]
    assert check["state"] == "unknown" and check["found"] == "No clearly dated jobs on the resume"


def test_cgpa_on_the_four_point_scale():
    assert resume_checks.parse_cgpa("3.65/4.00") == 3.65
    assert resume_checks.parse_cgpa("3.5 out of 4") == 3.5
    assert resume_checks.parse_cgpa("CGPA: 3.20") == 3.2
    assert resume_checks.parse_cgpa("3.8/5.00") is None
    assert resume_checks.parse_cgpa("First Class Honours") is None
    assert resume_checks.parse_cgpa("3.65") is None
    met = resume_checks.checks([school("3.65/4.00")], None, 3.0)[0]
    assert met == {"check": "cgpa", "requirement": "CGPA of at least 3.00 out of 4.00", "state": "met",
        "found": "3.65/4.00 (BSc Computer Science)"}
    assert resume_checks.checks([school("2.80/4.00")], None, 3.0)[0]["state"] == "not_met"


def test_cgpa_not_stated_or_uncited_is_unknown():
    assert resume_checks.checks([school(None)], None, 3.0)[0]["state"] == "unknown"
    assert resume_checks.checks([school("3.8/5.00")], None, 3.0)[0]["state"] == "unknown"
    # The figure must be in the fact's own quotation, not only in the model's field.
    assert resume_checks.checks([school("3.90/4.00", quote="BSc Computer Science")], None, 3.0)[0]["state"] == "unknown"


def test_any_qualification_meeting_the_minimum_meets_it():
    check = resume_checks.checks([school("2.50/4.00"), school("3.40/4.00", qualification="Diploma in IT")], None, 3.0)[0]
    assert check["state"] == "met" and "2.50/4.00" in check["found"] and "3.40/4.00" in check["found"]


def test_education_grade_is_optional_for_older_results():
    assert Education.model_validate({"institution": "UM", "citations": [{"segment_key": "s000001", "quote": "UM"}]}).grade is None


def test_long_jobs_may_cite_many_bullet_points():
    cites = [{"segment_key": "s000001", "quote": f"Bullet point {n}"} for n in range(12)]
    assert len(Employment.model_validate({"title": "AI Engineer", "citations": cites}).citations) == 12
