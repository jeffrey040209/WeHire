"""Interview competencies: behavioural competencies from company defaults and a library of suggestions. The
technical interview itself is the question bank (test_interview_questions)."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.interview_competencies import CompetencyDefaults, CompetenciesEdit
from app.services import interview_competencies as service


def test_old_technical_criteria_only_label_old_questions():
    row = SimpleNamespace(technical=[{"key": "aaaa1111", "level": "", "name": "Shared"}, {"key": "bbbb2222", "level": "senior", "name": "Design"}])
    names = service.legacy_names(row)
    assert names["aaaa1111"] == "Shared" and names["aaaa1111ju"] == "Shared" and names["bbbb2222"] == "Design"
    assert service.legacy_names(None) == {} and service._levels(None) == [""]
    assert service._levels(SimpleNamespace(levels=[{"level": "junior"}, {"level": "senior"}])) == ["junior", "senior"]


def test_keys_are_kept_assigned_and_deduplicated():
    items = service._keyed([{"key": "abcd1234", "name": "A"}, {"name": "B"}, {"key": "abcd1234", "name": "C"}])
    assert items[0]["key"] == "abcd1234" and items[1]["key"] and items[2]["key"] != "abcd1234"
    assert len({i["key"] for i in items}) == 3


def test_names_must_be_unique_ignoring_case():
    with pytest.raises(service.InterviewSetupError) as error:
        service._unique_names([{"name": "Teamwork"}, {"name": "teamwork"}], "competencies")
    assert error.value.status == 422


def test_built_in_defaults_are_valid_and_company_defaults_win(monkeypatch):
    CompetencyDefaults.model_validate({"competencies": service.DEFAULT_COMPETENCIES})
    monkeypatch.setattr(service, "_setting", lambda db: None)
    assert [c["name"] for c in service.company_defaults(None)][:2] == ["Integrity", "Teamwork spirit"]
    # Lists saved before the good / warning signals were removed still read.
    own = SimpleNamespace(value=[{"name": "Customer focus", "description": "Puts clients first.", "question": "", "good": ["x"], "warning": []}])
    monkeypatch.setattr(service, "_setting", lambda db: own)
    assert service.company_defaults(None) == [{"name": "Customer focus", "description": "Puts clients first.", "question": ""}]


def test_library_offers_the_defaults_then_fifty_suggestions_each_with_a_meaning_and_question():
    items = service.library()
    names = [c["name"].casefold() for c in items]
    assert len(items) == 58 and len(set(names)) == 58 and names[:2] == ["integrity", "teamwork spirit"]
    assert all(len(c["description"]) > 10 and len(c["question"]) > 30 and set(c) == {"name", "description", "question"} for c in items)
    CompetencyDefaults.model_validate({"competencies": items[:8]})


def test_edit_shape_trims_and_limits():
    edit = CompetenciesEdit.model_validate({"revision": 0,
        "competencies": [{"name": "  Team   work ", "question": "Tell me about a disagreement."}]})
    assert edit.competencies[0].name == "Team work" and edit.competencies[0].key is None
    # The vacancy-wide tech stack was removed (0064): sending it is refused, not silently dropped.
    with pytest.raises(ValidationError):
        CompetenciesEdit.model_validate({"revision": 0, "tech_stack": "n8n", "competencies": []})
    with pytest.raises(ValidationError):
        CompetenciesEdit.model_validate({"revision": 0, "competencies": [{"name": "Teamwork", "key": "BAD KEY"}]})
    with pytest.raises(ValidationError):
        CompetenciesEdit.model_validate({"revision": 0, "competencies": [{"name": f"Skill {n}"} for n in range(9)]})
    # Technical criteria are no longer part of the competencies.
    with pytest.raises(ValidationError):
        CompetenciesEdit.model_validate({"revision": 0, "technical": [{"name": "RAG design"}]})


# ---------- through the API, on both database backends ----------

from test_admin import administrator  # noqa: E402,F401 -- an HR administrator, signed in
from test_auth import ORIGIN, harness  # noqa: E402,F401


def signed_in(h, who="hr"):
    assert h.login(who=who).status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}


def test_competencies_start_from_defaults_then_saves_approves_and_returns_to_draft_on_edit(harness):
    h = harness
    headers = signed_in(h)
    url = f"/staff/vacancies/{h.vacancies[0].id}/interview-competencies"
    first = h.client.get(url).json()
    assert first["competency_set"]["status"] == "new" and first["competency_set"]["revision"] == 0 and "technical" not in first["competency_set"]
    assert [c["name"] for c in first["competency_set"]["competencies"]][:2] == ["Integrity", "Teamwork spirit"]
    assert first["role_approved"] is False and len(first["library"]) == 58

    body = {"revision": 0, "competencies": first["competency_set"]["competencies"][:2]}
    saved = h.client.put(url, json=body, headers=headers)
    assert saved.status_code == 200, saved.text
    card = saved.json()["competency_set"]
    assert card["status"] == "draft" and card["revision"] == 1 and "tech_stack" not in card
    assert [c["key"] for c in card["competencies"]] == [c["key"] for c in first["competency_set"]["competencies"][:2]]
    # An edit made from an older copy is refused instead of overwriting.
    assert h.client.put(url, json=body, headers=headers).status_code == 409
    assert h.client.post(f"{url}/approve", json={"revision": 0 + 2}, headers=headers).status_code == 409

    approved = h.client.post(f"{url}/approve", json={"revision": 1}, headers=headers).json()["competency_set"]
    assert approved["status"] == "approved" and approved["approved_by"] == "Hr Example" and approved["approved_at"]
    # Saving the same competencies again keeps them approved.
    same = h.client.put(url, json={**body, "revision": 1, "competencies": card["competencies"]}, headers=headers).json()["competency_set"]
    assert same["status"] == "approved" and same["revision"] == 2
    renamed = {**body, "revision": 2, "competencies": [{**card["competencies"][0], "name": "Clear communication"}, card["competencies"][1]]}
    after = h.client.put(url, json=renamed, headers=headers).json()["competency_set"]
    assert after["status"] == "draft" and after["approved_at"] is None and after["revision"] == 3
    assert after["competencies"][0]["key"] == card["competencies"][0]["key"]


def test_competencies_check_names_access_and_needs_a_competency_to_approve(harness):
    h = harness
    headers = signed_in(h)
    url = f"/staff/vacancies/{h.vacancies[0].id}/interview-competencies"
    twice = {"revision": 0, "competencies": [{"name": "Teamwork"}, {"name": "teamwork"}]}
    assert h.client.put(url, json=twice, headers=headers).status_code == 422
    assert h.client.post(f"{url}/approve", json={"revision": 1}, headers=headers).status_code == 409
    empty = h.client.put(url, json={"revision": 0, "competencies": []}, headers=headers)
    assert empty.status_code == 200
    assert h.client.post(f"{url}/approve", json={"revision": 1}, headers=headers).status_code == 422
    # Not assigned to the second vacancy; criteria drafting is gone.
    assert h.client.get(f"/staff/vacancies/{h.vacancies[1].id}/interview-competencies").status_code == 404
    assert h.client.post(f"{url}/draft", json={}, headers=headers).status_code in {404, 405}


def test_company_defaults_are_edited_in_administration_and_used_by_new_vacancies(administrator):
    h = administrator
    current = h.client.get("/admin/interview-competencies").json()
    assert current["built_in"] is True and len(current["competencies"]) == 4
    own = [{"name": "Customer focus", "description": "Puts clients first.", "question": "Tell me about a difficult client."}]
    saved = h.client.put("/admin/interview-competencies", json={"competencies": own}, headers=h.headers).json()
    assert saved["built_in"] is False and [c["name"] for c in saved["competencies"]] == ["Customer focus"]
    assert h.client.get("/admin/summary").json()["interview"] == 1
    fresh = h.client.get(f"/staff/vacancies/{h.vacancies[0].id}/interview-competencies").json()["competency_set"]
    assert [c["name"] for c in fresh["competencies"]] == ["Customer focus"]
    assert h.client.put("/admin/interview-competencies", json={"competencies": []}, headers=h.headers).status_code == 422
