"""Model replies are repaired where that cannot add or change a fact, retried once when they cannot be used, and
still rejected when they claim what the evidence does not support. Mocked providers only, no paid calls."""
import json
from types import SimpleNamespace

import pytest

from app.agents import recommendation
from app.prompts.correction import ARRAY_REPLY, CORRECTION
from app.agents.model_client import ProviderError, ReplyRejected, retry_once
from app.schemas.evidence import salvage_extraction
from app.schemas.model_output import half_step, list_reply, object_reply, whole_number
from app.schemas.review import Recommendation, settle_recommendation, validate_recommendation
from test_review import proposal, snapshot as recommendation_snapshot


@pytest.mark.parametrize("raw,expected", [
    ('[{"a": 1}]', {"a": 1}),                      # one object wrapped in an array (qwen4-max, job 830)
    ('```json\n{"a": 1}\n```', {"a": 1}),          # a Markdown code fence
    ('```\n[{"a": 1}]\n```', {"a": 1}),            # both
    # The answer sent as a chat message inside an array, its content the JSON object (qwen4-max, job 876).
    ('[{"role": "assistant", "content": "{\\"a\\": 1}"}]', {"a": 1}),
    ('{"role": "assistant", "content": "```json\\n{\\"a\\": 1}\\n```"}', {"a": 1}),
])
def test_a_wrapped_object_is_unwrapped(raw, expected):
    assert json.loads(object_reply(raw)) == expected


@pytest.mark.parametrize("raw", ['{"a": 1}', '[{"a": 1}, {"b": 2}]', '[{"id": "criterion-1"}]x', "not json", "",
    '[{"role": "assistant", "content": "not json"}]', '{"role": "assistant", "content": "x", "extra": 1}'])
def test_anything_else_is_left_for_validation(raw):
    assert object_reply(raw) == raw


def test_number_slips_are_read_never_inflated():
    assert whole_number(" 359 ") == 359 and whole_number("criterion-1") == "criterion-1" and whole_number(True) is True
    assert [half_step(v) for v in (3.25, 3.75, "2", 4, 4.5, -1, True)] == [3.0, 3.5, 2.0, 4, 4.5, -1, True]


class Context(SimpleNamespace):
    def check(self):
        pass


class Recorder:
    def __init__(self): self.calls = []
    def start(self, snapshot, number, parent, **meta): self.calls.append({"number": number, "parent": parent, **meta}); return len(self.calls)
    def response(self, *args): pass
    def finish(self, identifier, status, validation, *args, **kwargs): self.calls[identifier - 1]["validation"] = validation


class Replies:
    def __init__(self, *replies): self.replies, self.messages = list(replies), []
    def generate(self, snapshot, messages, context):
        self.messages.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def parse(raw):
    data = json.loads(raw)
    if "answer" not in data:
        raise ReplyRejected([{"type": "missing", "path": ["answer"]}], "Answer with the key answer.")
    return data["answer"]


def run(provider, recorder=None):
    return retry_once(Context(llm_recorder=recorder), SimpleNamespace(), [{"role": "user", "content": "PRIVATE RESUME"}], parse,
        provider=provider, agent_name="matching", purpose="matching", feedback=lambda error: [{"type": "x"}], log=lambda *a: None)


def test_one_retry_names_the_problem_without_values_and_is_linked_to_the_failed_call():
    provider, recorder = Replies('{"wrong": "PRIVATE VALUE"}', '[{"answer": 42}]'), Recorder()
    assert run(provider, recorder) == (42, 2)
    retry = provider.messages[1]
    # The rejected reply is not sent back: shown it, qwen4-max copied it word for word (jobs 837 and 848).
    assert len(retry) == 2 and "PRIVATE VALUE" not in json.dumps(retry)
    correction = retry[1]["content"]
    assert correction.startswith(CORRECTION.split("{")[0]) and '"path": ["answer"]' in correction
    assert "Answer with the key answer." in correction and "PRIVATE" not in correction
    assert [(c["number"], c["parent"], c["purpose"], c["validation"]) for c in recorder.calls] == [
        (1, None, "matching", "failed"), (2, 1, "repair", "passed")]


def test_a_bare_list_of_the_main_items_is_read_as_the_whole_answer():
    # qwen4-max sent only the interview questions, twice (job 837).
    two = '[{"question": "A?"}, {"question": "B?"}]'
    assert json.loads(list_reply(two, "questions", "question", assumptions=[])) == {
        "questions": [{"question": "A?"}, {"question": "B?"}], "assumptions": []}
    # A single question already unwrapped from its one-item array by object_reply.
    one = object_reply('[{"question": "A?"}]')
    assert json.loads(list_reply(one, "questions", "question")) == {"questions": [{"question": "A?"}]}
    # Nothing is guessed: items without the marker, an empty list, a proper object or bad JSON stay as they are.
    for raw in ('[{"title": "A"}]', "[]", '{"questions": [{"question": "A?"}]}', "not json"):
        assert list_reply(raw, "questions", "question") == raw


def test_an_array_reply_gets_a_plain_retry_message():
    provider = Replies('[{"x": 1}, {"x": 2}]', '{"answer": 3}')
    assert run(provider) == (3, 2)
    assert ARRAY_REPLY in provider.messages[1][1]["content"]
    provider = Replies('{"wrong": 1}', '{"answer": 3}')
    run(provider)
    assert ARRAY_REPLY not in provider.messages[1][1]["content"]


def test_a_second_unusable_reply_fails_with_no_third_call():
    provider = Replies("not json", "{}", '{"answer": 1}')
    with pytest.raises(ProviderError) as failure:
        run(provider)
    assert failure.value.code == "invalid_model_output" and failure.value.calls == 2 and len(provider.replies) == 1


@pytest.mark.parametrize("code", ["provider_configuration", "provider_temporary"])
def test_provider_errors_are_never_retried_here(code):
    provider = Replies(ProviderError(code), '{"answer": 1}')
    with pytest.raises(ProviderError, match=code):
        run(provider)
    assert len(provider.messages) == 1


def fact(**fields):
    return {**fields, "citations": [{"segment_key": "s1", "quote": "Python developer"}]}


def test_extraction_is_salvaged_fact_by_fact():
    reply = {"skills": [fact(name="Python"), fact(name="Python"), {"name": "No citation"}, fact(name="  "), "junk"],
        "employment": [fact(title="Intern", employment_type="Full-time", start_month="2022-8", end_month="Present", extra="x"),
                       fact(title="Barista", employment_type="Industrial Training", start_month="Aug 2022")],
        "candidate_email": {"value": "a@example.com", "citation": {"segment_key": "bad", "quote": "x"}}, "unknown": 1}
    cleaned, dropped = salvage_extraction(reply)
    assert [s["name"] for s in cleaned["skills"]] == ["Python"] and dropped == 4  # repeat, uncited, blank, junk
    first, second = cleaned["employment"]
    assert (first["employment_type"], first["start_month"], first["end_month"]) == ("full_time", "2022-08", "present")
    assert first["citations"] == [{"segment_key": "s000001", "quote": "Python developer"}] and "extra" not in first
    assert (second["employment_type"], second["start_month"]) == ("internship", None)  # unreadable month left out
    assert cleaned["projects"] == cleaned["education"] == [] and "candidate_email" not in cleaned and "unknown" not in cleaned


def test_an_empty_or_wholly_unusable_extraction_still_fails():
    assert salvage_extraction({}) == ({}, 0)       # no fact list at all: validation rejects it
    with pytest.raises(ValueError, match="No usable facts"):
        salvage_extraction({"skills": [{"name": "No citation"}]})


@pytest.mark.parametrize("state,category,expected", [
    ("not_met", "priority_review", "requirement_check"),   # unmet mandatory answers always come first
    ("unknown", "lower_match", "requirement_check"),
    ("met", "requirement_check", "standard_review"),       # nothing left to check
    ("met", "processing_issue", "standard_review"),        # only the backend reports processing issues
    ("met", "priority_review", "priority_review"),
])
def test_known_category_rules_are_settled_not_failed(state, category, expected):
    output = Recommendation.model_validate(proposal(category))
    snap = recommendation_snapshot(state)
    settle_recommendation(output, snap)
    assert output.category == expected and (expected == "lower_match" or output.lower_match_basis == [])
    validate_recommendation(output, snap)


def test_gaps_for_unknown_or_repeated_criteria_are_dropped():
    reply = proposal("standard_review", True)
    reply["gaps"] = [*reply["gaps"], {**reply["gaps"][0]}, {"criterion_id": "999", "significance": "High", "explanation": "x"}]
    output = Recommendation.model_validate(reply)
    assert output.gaps[2].significance == "significant" and output.gaps[2].criterion_id == 999
    assert settle_recommendation(output, recommendation_snapshot(zero=True)) == ["gaps_dropped"]
    assert [g.criterion_id for g in output.gaps] == [2]


def test_a_list_of_criteria_instead_of_a_recommendation_needs_the_retry():
    """The qwen4-max reply of jobs 823/828/829: nothing in it is a recommendation, so it is asked again."""
    criteria = json.dumps([{"id": "criterion-1", "name": "AI-Assisted Prototyping", "rating": 3.5}])
    provider = Replies(criteria, json.dumps(proposal()))
    result = recommendation.run(Context(), recommendation_snapshot(), provider=provider)
    assert result["model_calls"] == 2 and result["output"]["category"] == "standard_review"
