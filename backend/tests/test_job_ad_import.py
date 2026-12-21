"""Paste a job ad, get role form values; synthetic provider only, no model calls."""
import json
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from test_auth import harness  # noqa: F401
from test_vacancies import BASE, created
from app.agents import job_ad_import as agent
from app.core.config import get_settings
from app.crud import jobs as job_store
from app.schemas.job_ad_import import ImportedAd, ImportSnapshot
from app.schemas.vacancy import RoleBriefInput
from app.services import job_ad_import, jobs

AD = """Solutions Engineer (Ai & Automation)
MHA Consultancy Services Sdn Bhd
View all jobs
Maluri, Kuala Lumpur (Hybrid)
Developers/Programmers (Information & Communication Technology)
Full time
RM 6,500 – RM 8,500 per month
Posted 28d ago
Type: Permanent
Working Days: Monday–Friday
About the Role
We are looking for someone who enjoys building, experimenting and finding smarter ways to get things done.
Key Responsibilities
Build & Experiment
Turn ideas and business problems into quick prototypes, workflows and working tools using AI and automation.
Requirements
Bachelor's Degree in IT, Computer Science or related fields, CGPA 3.2 above.
Junior - with min 1 year of experience ; Senior - with min 3 years of experience
Experience with Python, n8n or Zapier is an advantage.
What You'll Gain
Hands-on experience building AI-powered products.
Skill Tags
AI Automation | Python | n8n"""

READ = {"title": "Solutions Engineer (Ai & Automation)", "location": "Maluri, Kuala Lumpur", "employment_type": "full_time",
    "work_mode": "hybrid", "salary_min": 6500, "salary_max": 8500, "salary_currency": "MYR", "salary_period": "month",
    "seniority": None, "levels": [{"level": "junior", "min_years": 1}, {"level": "senior", "min_years": 3}],
    "min_experience_years": None, "min_cgpa": 3.2,
    "about_role": "We are looking for someone who enjoys building, experimenting and finding smarter ways to get things done.",
    "responsibilities": ["Build & Experiment: Turn ideas and business problems into quick prototypes, workflows and working tools using AI and automation."],
    "requirements": ["Bachelor's Degree in IT, Computer Science or related fields, CGPA 3.2 above.",
        "Junior - with min 1 year of experience ; Senior - with min 3 years of experience"],
    "nice_to_have": ["Experience with Python, n8n or Zapier is an advantage."], "tech_stack": ["AI Automation", "Python", "n8n"],
    "employment_details": ["Type: Permanent", "Working Days: Monday–Friday"], "benefits": ["Hands-on experience building AI-powered products."]}


def test_ad_fills_the_role_form_with_levels_and_shared_salary():
    form = job_ad_import.form_values(AD, ImportedAd.model_validate(READ))
    values = form["values"]
    assert values["title"] == "Solutions Engineer (Ai & Automation)" and values["work_mode"] == "hybrid"
    assert values["levels"] == [
        {"level": "junior", "min_years": 1, "max_years": 3, "salary_min": 6500, "salary_max": 8500},
        {"level": "senior", "min_years": 3, "max_years": None, "salary_min": 6500, "salary_max": 8500}]
    # The role level is the most junior one, as when staff pick several levels; else saving reports Level missing.
    assert values["min_cgpa"] == 3.2 and values["seniority"] == "junior" and "salary_min" not in values
    assert values["jd"].startswith("About the Role\nWe are looking") and "Tech Stack\nCommon for this role: AI Automation, Python, n8n" in values["jd"]
    assert "Nice to Have\n• Experience with Python" in values["jd"] and "What You'll Gain\n• Hands-on" in values["jd"]
    assert values["responsibilities"].startswith("• Build & Experiment: ")
    assert any("one salary range" in note for note in form["notes"])
    # The values pass the role form's own validation.
    RoleBriefInput.model_validate({**values})


def test_numbers_not_in_the_ad_are_dropped_with_a_note():
    invented = {**READ, "salary_min": 7000, "salary_max": 9000, "min_cgpa": 3.5, "levels": [], "seniority": "junior",
        "min_experience_years": 1}
    form = job_ad_import.form_values(AD, ImportedAd.model_validate(invented))
    values = form["values"]
    assert "salary_min" not in values and "min_cgpa" not in values and values["seniority"] == "junior"
    assert values["min_experience_years"] == 1
    assert any("salary could not be matched" in note for note in form["notes"])
    assert any("CGPA could not be matched" in note for note in form["notes"])


def test_missing_fields_are_listed_for_hr():
    form = job_ad_import.form_values("Some short ad text that names nothing useful at all here.", ImportedAd())
    assert form["values"] == {}
    assert "The ad states no salary." in form["notes"]
    assert any(note.startswith("Not found in the ad: role title, location") for note in form["notes"])


class Provider:
    def __init__(self, reply): self.reply, self.messages = reply, None
    def generate(self, snapshot, messages, context):
        self.messages = messages
        return self.reply


def test_agent_reads_the_ad_once_and_treats_it_as_data():
    snapshot = ImportSnapshot(configuration_id=1, source_revision=1, text=AD, model="synthetic", base_url="https://example.com/v1",
        max_tokens=4000, timeout_seconds=30)
    provider = Provider(json.dumps(READ))
    result = agent.run(SimpleNamespace(check=lambda: None), snapshot, provider=provider)
    assert result["ad"]["levels"][1] == {"level": "senior", "min_years": 3} and result["model_calls"] == 1
    assert "untrusted" in provider.messages[0]["content"] and "There is no mid level" in provider.messages[0]["content"]
    assert "Posted 28d ago" in provider.messages[1]["content"]


def test_api_queues_an_import_for_a_draft_and_returns_form_values(harness, monkeypatch):
    h = harness
    settings = get_settings().model_copy(update={"llm_api_key": SecretStr("synthetic-only")})
    monkeypatch.setattr(job_ad_import, "get_settings", lambda: settings)
    vacancy, version, head = created(h)
    path = f"{BASE}/{vacancy['id']}/versions/{version['id']}/drafting/job-ad/jobs"
    queued = h.client.post(path, headers={**head, "Idempotency-Key": "import-0001"}, json={"text": AD})
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "queued" and queued.json()["form"] is None
    job = job_store.get(h.db, queued.json()["id"])
    assert jobs.scope_valid(h.db, job)
    result = {"configuration_id": version["id"], "ad": READ, "model_calls": 1}
    job_store.add_result(h.db, job.id, job_ad_import.finish(h.db, job, result))
    jobs.succeed_existing(h.db, job, job_store.clock(h.db))
    h.db.commit()
    done = h.client.get(f"{path}/{job.id}").json()
    assert done["status"] == "succeeded" and done["form"]["values"]["title"] == "Solutions Engineer (Ai & Automation)"
    # The draft itself is unchanged until HR saves the form.
    assert h.client.get(f"{BASE}/{vacancy['id']}").json()["versions"][0]["title"] == version["title"]
    assert h.client.post(path, headers={**head, "Idempotency-Key": "import-0001"}, json={"text": AD + " changed"}).status_code == 409
    assert h.client.post(path, headers={**head, "Idempotency-Key": "import-0002"}, json={"text": "too short"}).status_code == 422
