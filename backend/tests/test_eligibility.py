"""Deterministic exhaustive answer mappings; no provider or model dependency."""
from itertools import product
import pytest
from pydantic import ValidationError
from app.agents.eligibility import evaluate
from app.schemas.eligibility import SubmitAnswers
from app.agents.recommendation import without_notes

RULES=[{"rule_id":17,"name":"Arrangement","requirement":"Approved requirement"}]

def items(policy="all",count=2):
    return [{"id":i+1,"rule_id":17,"kind":"question","question":f"Condition {i+1}?","position":i+1,"combination":policy} for i in range(count)]

@pytest.mark.parametrize("policy",["all","any"])
@pytest.mark.parametrize("values",list(product(["yes","no","need_to_discuss",None],repeat=3)))
def test_exhaustive_three_condition_mapping(policy,values):
    expected=("not_met" if "no" in values else "met" if all(v=="yes" for v in values) else "unknown") if policy=="all" else ("met" if "yes" in values else "not_met" if all(v=="no" for v in values) else "unknown")
    result=evaluate(RULES,items(policy,3),dict(enumerate(values,1)))
    assert result["rules"][0]["state"]==expected
    assert result["state"]==expected and result["basis"]=="candidate_reported"

@pytest.mark.parametrize("flags",[{"available":False},{"published":False},{"consistent":False}])
def test_blocked_sources_never_met(flags):
    assert evaluate(RULES,items(),{1:"yes",2:"yes"},**flags)["state"]=="unknown"


def test_review_flags_missing_and_invalid_groups_are_unknown():
    for group in [[],[{"id":1,"rule_id":17,"kind":"review_flag"}],items("bad"),items()[::-1][:1]]:
        assert evaluate(RULES,group,{1:"yes",2:"yes"})["state"]=="unknown"
    assert evaluate([],[],{})["state"]=="no_mandatory_checks"

@pytest.mark.parametrize("extra",[{"candidate_id":1},{"answers":[{"question_id":1,"answer":"met"}]},{"answers":[{"question_id":1,"answer":"yes"}]*2},{"answers":[{"question_id":"1","answer":"yes"}]}])
def test_strict_input_and_identity_boundaries(extra):
    with pytest.raises(ValidationError):SubmitAnswers.model_validate({"configuration_id":1,"questionnaire_id":1,"answers":[],**extra})


def test_answer_notes_reach_hr_but_never_change_the_outcome():
    note = "No, I can start on 15 April after my notice period."
    with_note = evaluate(RULES, items("all", 1), {1: "no"}, notes={1: note})
    assert with_note["state"] == "not_met" == evaluate(RULES, items("all", 1), {1: "no"})["state"]
    assert with_note["rules"][0]["questions"][0]["note"] == note
    assert evaluate(RULES, items("all", 1), {1: "yes"})["rules"][0]["questions"][0]["note"] is None
    # Blank notes are stored as none; long notes are rejected.
    payload = {"configuration_id": 1, "questionnaire_id": 1, "answers": [{"question_id": 1, "answer": "no", "note": "   "}]}
    assert SubmitAnswers.model_validate(payload).answers[0].note is None
    with pytest.raises(ValidationError):
        SubmitAnswers.model_validate({**payload, "answers": [{"question_id": 1, "answer": "no", "note": "x" * 1001}]})
    # The recommendation prompt gets the outcome without the candidate's free text.
    cleaned = without_notes({"current": with_note})
    assert "note" not in cleaned["current"]["rules"][0]["questions"][0] and cleaned["current"]["state"] == "not_met"
    assert with_note["rules"][0]["questions"][0]["note"] == note  # The original is untouched.
