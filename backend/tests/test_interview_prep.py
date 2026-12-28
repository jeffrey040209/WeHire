"""Interview prep sheet: gaps and strengths from the screening, things to confirm, and the AI follow-up questions."""
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.agents import interview_prep as agent
from app.agents.model_client import ProviderError
from app.prompts.interview_prep import SYSTEM_PROMPT
from app.schemas.interview_prep import PrepEdit, PrepOutput, PrepSnapshot
from app.services import interview_prep as prep


def criterion(cid, name, rating, weight="10.00", quotes=("Built things",), explanation="Rated from the resume."):
    return {"criterion_id": cid, "name": name, "description": f"{name} description", "weight": weight, "state": "assessed",
        "rating": rating, "explanation": explanation, "citations": [{"evidence_id": 1, "source_id": 1, "quote": q} for q in quotes]}


CALCULATION = {"final_total": "78.00", "criteria": [
    criterion(1, "LLM application development", 4, quotes=("Built 3 production LLM automations",)),
    criterion(2, "User feedback & iteration", 2, weight="15.00"),
    criterion(3, "Stakeholder communication", 1),
    criterion(4, "Cloud deployment", 2, weight="5.00"),
    criterion(5, "Workflow automation", 3.5, quotes=("Replaced 6 manual steps with n8n",)),
    criterion(6, "Team leadership", 0, quotes=()),
    criterion(7, "Python", 1.5, weight="20.00"),
    criterion(8, "SQL", 2, weight="1.00"),
]}
RECOMMENDATION = {"gaps": [{"criterion_id": 3, "significance": "significant", "explanation": "No sign of working with non-technical teams."}]}


def test_gaps_are_the_weakest_mentioned_criteria_lowest_rating_then_highest_weight():
    gaps = prep.gaps_from(CALCULATION, RECOMMENDATION)
    # 1 (Stakeholder), 1.5 (Python), then the 2s by weight (15 before 5); SQL is the fifth and is cut.
    assert [g["criterion_id"] for g in gaps] == [3, 7, 2, 4]
    assert gaps[0]["why"] == "No sign of working with non-technical teams." and gaps[0]["significance"] == "significant"
    assert gaps[1]["why"] == "Rated from the resume." and gaps[1]["quotes"] == ["Built things"]
    # Rated 0 with nothing quoted is "not on the resume": a question to confirm, never a gap.
    assert 6 not in {g["criterion_id"] for g in gaps}
    assert prep.gaps_from({"criteria": []}) == [] and prep.gaps_from(None) == []


def test_strengths_are_rated_three_or_more_with_their_first_quote():
    strengths = prep.strengths_from(CALCULATION)
    assert [(s["criterion_id"], s["quote"]) for s in strengths] == [(1, "Built 3 production LLM automations"), (5, "Replaced 6 manual steps with n8n")]


def test_confirm_lists_open_checks_unmet_answers_contradictions_and_unmentioned_criteria():
    view = {"calculation": CALCULATION, "resume_checks": [
            {"check": "cgpa", "requirement": "CGPA of at least 3.00 out of 4.00", "state": "unknown", "found": "No CGPA on the 4.00 scale is stated on the resume"},
            {"check": "experience", "requirement": "At least 4 years", "state": "not_met", "found": "2.5 years"},
            {"check": "experience", "requirement": "met one", "state": "met", "found": "5 years"}],
        "eligibility": {"current": {"basis": "candidate_reported", "rules": [
            {"rule_id": 11, "name": "Work permit", "requirement": "Valid Malaysian work permit", "state": "unknown",
             "questions": [{"question": "Do you hold a valid work permit?", "answer": "need_to_discuss", "note": "Renewing in March"}]},
            {"rule_id": 12, "name": "Degree", "requirement": "Bachelor's in Computer Science", "state": "met",
             "questions": [{"question": "Do you have a CS degree?", "answer": "yes"}]}]}},
        "quality": {"issues": [{"kind": "answer_contradiction", "rule_id": 12, "summary": "Resume shows a Diploma in IT."},
            {"kind": "unsupported_claim", "summary": "ignored"}]}}
    items = prep.confirm_items(view)
    assert [(i["kind"], i["state"]) for i in items] == [("cgpa", "not_stated"), ("experience", "below"), ("eligibility", "unclear"),
        ("contradiction", "contradicted"), ("criterion", "no_evidence")]
    assert items[0]["question"].startswith("What was your final CGPA")
    assert items[2]["found"] == 'Answered: Need to discuss · "Renewing in March"' and "valid work permit" in items[2]["question"]
    assert items[3]["title"] == "Degree: resume differs" and items[3]["found"] == "Resume shows a Diploma in IT."
    assert items[4]["title"] == "Team leadership: not on the resume"
    # External resumes have no candidate answers, so eligibility rules never appear for them.
    external = {**view, "eligibility": {"current": {"basis": "external_screening", "rules": view["eligibility"]["current"]["rules"]}}}
    assert "eligibility" not in {i["kind"] for i in prep.confirm_items(external)}


def snapshot(**changes):
    gaps = [{k: g[k] for k in ("criterion_id", "name", "description", "rating", "why", "quotes")} for g in prep.gaps_from(CALCULATION, RECOMMENDATION)]
    values = dict(application_id=5, screening_result_id=9, configuration_id=3, source_revision=1, role_title="Solutions Engineer",
        level="senior", round_name="First interview", gaps=gaps, model="test-model", base_url="https://llm.example.com",
        temperature=0.2, max_tokens=2000, timeout_seconds=60)
    return PrepSnapshot.model_validate({**values, **changes})


class Context:
    llm_recorder = None

    def check(self):
        pass


def reply(*criterion_ids, count=2):
    return json.dumps({"gaps": [{"criterion_id": cid, "questions": [
        {"question": f"Tell me about a time you handled criterion {cid}, case {n}.", "look_for": "A concrete example with a result."}
        for n in range(count)]} for cid in criterion_ids]})


class Provider:
    def __init__(self, *replies):
        self.replies, self.messages = list(replies), []

    def generate(self, snap, messages, ctx):
        self.messages.append(messages)
        return self.replies.pop(0)


def test_agent_keeps_known_criteria_in_order_and_cuts_to_three_questions():
    provider = Provider(reply(4, 99, 3, 3, 7, count=5))
    result = agent.run(Context(), snapshot(), provider=provider)
    assert [g["criterion_id"] for g in result["output"]["gaps"]] == [3, 7, 4]
    assert all(len(g["questions"]) == 3 for g in result["output"]["gaps"]) and result["model_calls"] == 1
    user = provider.messages[0][1]["content"]
    assert "Stakeholder communication" in user and "No sign of working with non-technical teams." in user and '"senior"' in user
    assert "Do not ask about age, health, family" in SYSTEM_PROMPT and "look_for" in SYSTEM_PROMPT


def test_agent_retries_once_then_fails_when_no_question_fits_a_known_criterion():
    provider = Provider(reply(99), reply(98))
    with pytest.raises(ProviderError):
        agent.run(Context(), snapshot(), provider=provider)
    assert len(provider.messages) == 2


def test_an_interview_held_before_snapshots_shows_the_questions_of_its_feedback_form(monkeypatch):
    items = [{"section": "technical", "key": "tqa1b2c3d", "title": "Retrieval grounding", "question": "Old junior question?", "type": "concept",
              "description": "", "answer": "Retrieve first.", "solution": "", "points": ["Retrieves first"], "levels": ["W", "P", "G", "E"],
              "red_flags": [], "follow_ups": []},
             {"section": "hr", "key": "hc0ffee12", "title": "Communication", "question": "Tell me about…", "type": "", "description": "",
              "answer": "", "solution": "", "points": [], "levels": [], "red_flags": [], "follow_ups": []}]
    monkeypatch.setattr(prep.competencies, "state_for", lambda db, row: None)
    monkeypatch.setattr(prep.store, "feedback_form", lambda db, interview_id: SimpleNamespace(level="junior", items=items))
    monkeypatch.setattr(prep.interview_questions, "for_prep", lambda db, vacancy_id, state: [{"question": "Redrafted question?", "level": "junior"}])
    shown = prep._role_questions(None, SimpleNamespace(id=3), SimpleNamespace(vacancy_id=5), None, "junior")
    assert [(q["question"], q["topic"], q["look_for"], q["answer_levels"]) for q in shown] == [
        ("Old junior question?", "Retrieval grounding", ["Retrieves first"], ["W", "P", "G", "E"])]
    # Without a form there is nothing better to show than the questions as they are now.
    monkeypatch.setattr(prep.store, "feedback_form", lambda db, interview_id: None)
    assert [q["question"] for q in prep._role_questions(None, SimpleNamespace(id=3), SimpleNamespace(vacancy_id=5), None, "junior")] == ["Redrafted question?"]


def test_the_sheet_shows_only_the_role_questions_of_the_candidates_level(monkeypatch):
    bank = [{"question": "Junior question?", "level": "junior"}, {"question": "Senior question?", "level": "senior"},
            {"question": "Any level question?", "level": ""}]
    monkeypatch.setattr(prep.interview_questions, "for_prep", lambda db, vacancy_id, state: bank)
    monkeypatch.setattr(prep.competencies, "state_for", lambda db, row: None)
    application = SimpleNamespace(vacancy_id=5)
    assert [q["question"] for q in prep._role_questions(None, None, application, None, "junior")] == ["Junior question?", "Any level question?"]
    # Not placed at a level yet: every level's questions, and the sheet offers the level switch.
    assert len(prep._role_questions(None, None, application, None, "")) == 3


def test_reply_and_edit_shapes():
    with pytest.raises(ValidationError):
        PrepOutput.model_validate({"gaps": []})
    with pytest.raises(ValidationError):
        PrepOutput.model_validate({"gaps": [{"criterion_id": 1, "questions": [{"question": "Short?", "look_for": "Anything at all here."}]}]})
    edit = PrepEdit.model_validate({"gaps": [{"criterion_id": 3, "questions": [{"question": "  Who   did you report to? "}]}]})
    assert edit.gaps[0].questions[0].question == "Who did you report to?" and edit.gaps[0].questions[0].source == "staff"


def test_finish_saves_ai_questions_and_keeps_staff_questions_for_the_same_screening(monkeypatch):
    staff_question = {"question": "What did the finance team say?", "look_for": "", "source": "staff"}
    row = SimpleNamespace(job_id=40, screening_result_id=9, generated_at=None, gaps=[
        {"criterion_id": 3, "questions": [{"question": "old ai", "look_for": "old", "source": "ai"}, staff_question]},
        {"criterion_id": 4, "questions": [staff_question]}])
    monkeypatch.setattr(prep.store, "prep", lambda db, app_id, lock=False: row)
    snap = snapshot()
    job = SimpleNamespace(id=40, application_id=5, payload=snap.model_dump(mode="json"))
    raw = agent.run(Context(), snap, provider=Provider(reply(3, 7)))
    prep.finish(None, job, raw)
    by_id = {g["criterion_id"]: g["questions"] for g in row.gaps}
    assert [q["source"] for q in by_id[3]] == ["ai", "ai", "staff"] and "old ai" not in json.dumps(row.gaps)
    assert [q["source"] for q in by_id[7]] == ["ai", "ai"] and by_id[4] == [staff_question]
    assert isinstance(row.generated_at, datetime) and row.generated_at.tzinfo == UTC
    # Another job's result, or a result for a different screening, is refused.
    with pytest.raises(ValueError):
        prep.finish(None, SimpleNamespace(id=41, application_id=5, payload=job.payload), raw)
    with pytest.raises(ValueError):
        prep.finish(None, job, {**raw, "screening_result_id": 10})
