"""Candidate profiles: links, job lengths and ordering read from stored resume facts (no AI)."""
import io
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace

from pypdf import PdfWriter
from pypdf.annotations import Link

from app.services import candidate_profiles as cp


def fact(category, ordinal, citations=None, **fields):
    return SimpleNamespace(category=category, ordinal=ordinal, fields=fields, citations=citations or [{"quote": "header"}])


def test_links_take_one_linkedin_one_github_and_two_other_sites():
    text = ("Find me at linkedin.com/in/sample-person and https://www.linkedin.com/in/sample-person-123/ "
        "code: github.com/sample-dev/project, www.sample-portfolio.example.com, https://doi.org/10.1000/x, "
        "mailto:someone@example.com https://blog.example.com/posts. https://third.example.com")
    links = cp.links_from(text)
    assert links == [{"kind": "linkedin", "url": "https://linkedin.com/in/sample-person"},
        {"kind": "github", "url": "https://github.com/sample-dev"},
        {"kind": "website", "url": "https://www.sample-portfolio.example.com"},
        {"kind": "website", "url": "https://blog.example.com/posts"}]
    assert cp.links_from("") == [] and cp.links_from(None) == []


def test_hidden_links_are_read_from_pdf_and_docx_files():
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.add_annotation(0, Link(rect=(10, 10, 50, 20), url="https://www.linkedin.com/in/sample-person"))
    pdf = io.BytesIO()
    writer.write(pdf)
    assert cp.file_links(pdf.getvalue(), "pdf") == ["https://www.linkedin.com/in/sample-person"]

    docx = io.BytesIO()
    with zipfile.ZipFile(docx, "w") as archive:
        archive.writestr("word/_rels/document.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://github.com/sample-dev" TargetMode="External"/>'
            '<Relationship Id="r2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    assert cp.file_links(docx.getvalue(), "docx") == ["https://github.com/sample-dev"]
    # A damaged file shows no extra links instead of failing the profile.
    assert cp.file_links(b"not a pdf", "pdf") == [] and cp.file_links(b"", "docx") == []


def test_job_length_counts_both_ends_and_present_runs_to_this_month():
    today = datetime(2026, 12, 23, tzinfo=UTC)
    assert cp.months_between("2023-01", "2023-04", today) == 4
    assert cp.months_between("2026-03", "present", today) == 10
    assert cp.months_between("2024-05", "2023-01", today) is None and cp.months_between(None, "2023-01", today) is None


def test_summary_orders_current_jobs_first_education_highest_first_and_dedupes_skills():
    facts = [
        fact("employment", 1, title="Intern", employer="Old Co", start_month="2019-05", end_month="2019-08"),
        fact("employment", 2, title="Engineer", employer="Middle Co", start_month="2020-01", end_month="2022-12",
             citations=[{"quote": "Engineer | Middle Co"}, {"quote": "Built the data warehouse"}]),
        fact("employment", 3, title="Lead", employer="Now Co", start_date="Jan 2023", end_date="Present", start_month="2023-01"),
        fact("education", 1, institution="Sample School", qualification="SPM"),
        fact("education", 2, institution="Sample University", qualification="Bachelor of Computer Science (Honours)", grade="3.62/4.00"),
        fact("education", 3, institution="Sample College", qualification="Diploma in IT"),
        fact("skills", 1, name="Python"), fact("skills", 2, name="python"), fact("skills", 3, name="SQL"),
        fact("projects", 1, name="Dashboard", description="A dashboard", technologies=["React"]),
    ]
    summary = cp.summarise(facts, "github.com/sample-dev")
    assert [j["employer"] for j in summary["jobs"]] == ["Now Co", "Middle Co", "Old Co"]
    assert summary["jobs"][0]["current"] and summary["jobs"][2]["months"] == 4 and "quotes" not in summary["jobs"][1]
    assert [e["institution"] for e in summary["education"]] == ["Sample University", "Sample College", "Sample School"]
    assert summary["skills"] == ["Python", "SQL"] and summary["projects"][0]["technologies"] == ["React"]
    assert summary["links"] == [{"kind": "github", "url": "https://github.com/sample-dev"}]
