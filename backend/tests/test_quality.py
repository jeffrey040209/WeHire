"""Quality Validation Agent contracts; mocked provider, no paid calls, no DB."""
import json
from types import SimpleNamespace
import pytest
from test_review import snapshot as recommendation_snapshot, proposal
from app.agents import quality_validation
from app.agents.model_client import ProviderError
from app.prompts.quality_validation import feedback
from app.schemas.quality import QualitySnapshot, QualityOutput, QualityIssue, validate_quality, settle_quality, verdict, rerun_target, contradicted

RULES = {"current": {"state": "met", "rules": [{"rule_id": 7, "name": "Minimum experience", "requirement": "At least 3 years.",
    "state": "met", "reason": "all_conditions_confirmed",
    "questions": [{"question_id": 1, "question": "Do you have 3+ years?", "position": 1, "answer": "yes", "condition_state": "met"}]}]}}
CITE = {"evidence_id": 1, "source_id": 1, "quote": "Python developer"}


def snapshot(**changes):
    base = recommendation_snapshot().model_dump(mode="json")
    return QualitySnapshot(**{**base, "eligibility": RULES, "recommendation_id": 3,
        "recommendation": proposal(), "today": "2026-12-08", **changes})


def issue(kind="answer_contradiction", severity="critical", **extra):
    return {"kind": kind, "severity": severity, "summary": "Resume shows about 6 months of employment.",
            "rule_id": 7 if kind == "answer_contradiction" else None, "citations": [CITE], **extra}


def test_valid_issues_pass_and_derive_verdict():
    out = QualityOutput.model_validate({"issues": [issue(), issue("rating_inconsistency", "warning", criterion_id=1)]})
    validate_quality(out, snapshot())
    dumped = [i.model_dump(mode="json") for i in out.issues]
    assert verdict(dumped) == "manual_review" and verdict(dumped[1:]) == "warnings" and verdict([]) == "passed"


@pytest.mark.parametrize("change,error", [
    ({"rule_id": 99}, "unknown_rule_id"),
    ({"citations": []}, "contradiction_needs_rule_and_citations"),
    ({"rule_id": None}, "contradiction_needs_rule_and_citations"),
    ({"kind": "version_mismatch"}, "backend_owned_issue_kind"),
    ({"citations": [{**CITE, "quote": "invented"}]}, "unsupported_quotation"),
    ({"kind": "rating_inconsistency", "rule_id": None}, "rating_issue_needs_criterion"),
    ({"kind": "unsupported_claim", "rule_id": None, "criterion_id": 99}, "unknown_criterion_id"),
])
def test_rejects_unsupported_issues(change, error):
    """The final gate is unchanged: anything settle_quality did not repair still fails here."""
    with pytest.raises(ValueError, match=error):
        validate_quality(QualityOutput(issues=[QualityIssue.model_validate({**issue(), **change})]), snapshot())


def test_unsupported_issues_are_settled_before_the_gate():
    """Unknown ids are cleared and an issue left without what its kind needs is dropped, never the whole check."""
    issues = [{**issue(), "rule_id": 99}, {**issue(), "citations": []}, {**issue("unsupported_claim"), "criterion_id": 99},
        {**issue("rating_inconsistency"), "rule_id": None}, issue(), {**issue(), "kind": "version_mismatch"}, {"kind": "nope"}]
    out = QualityOutput.model_validate({"issues": issues})
    assert len(out.issues) == 5  # version_mismatch is backend-only and "nope" is no kind: both dropped at once
    assert settle_quality(out, snapshot()) == 3
    assert [(i.kind, i.rule_id, i.criterion_id) for i in out.issues] == [("unsupported_claim", None, None), ("answer_contradiction", 7, None)]
    validate_quality(out, snapshot())


def test_rerun_is_bounded_and_never_for_candidate_contradictions():
    s = snapshot(allow_rerun=True)
    rating = issue("rating_inconsistency", criterion_id=1)
    assert rerun_target([rating], s) == "matching"
    assert rerun_target([issue("recommendation_inconsistency")], s) == "recommendation"
    assert rerun_target([issue()], s) is None
    assert rerun_target([{**rating, "severity": "warning"}], s) is None
    assert rerun_target([rating], snapshot(allow_rerun=False, round=1)) is None
    drift = QualityIssue(kind="version_mismatch", severity="warning", summary="Newer requirements.").model_dump(mode="json")
    assert rerun_target([rating, drift], s) is None
    assert feedback([rating, {**rating, "severity": "warning"}]) == ["rating_inconsistency (criterion 1): " + rating["summary"]]


def test_contradiction_routes_to_requirement_check():
    assert contradicted(SimpleNamespace(data={"issues": [issue()]}))
    assert not contradicted(SimpleNamespace(data={"issues": [issue(severity="warning")]})) and not contradicted(None)


@pytest.mark.parametrize("raw_severity,expected", [("warning,", "warning"), ("critical,", "critical")])
def test_agent_accepts_a_single_extra_comma_in_known_severity(raw_severity, expected):
    report = {"issues": [
        issue("rating_inconsistency", "warning", criterion_id=1),
        issue("unsupported_claim", raw_severity, criterion_id=1),
    ]}
    provider = SimpleNamespace(generate=lambda *args: json.dumps(report))

    result = quality_validation.run(SimpleNamespace(check=lambda: None), snapshot(), provider=provider)

    assert result["model_calls"] == 1
    assert [row["severity"] for row in result["output"]["issues"]] == ["warning", expected]


def test_agent_reads_an_unknown_severity_as_a_warning_and_never_keeps_an_invented_quote():
    finding = issue("unsupported_claim", "major,", criterion_id=1)
    finding["citations"] = [{**CITE, "quote": "invented"}]
    provider = SimpleNamespace(generate=lambda *args: json.dumps({"issues": [finding]}))
    result = quality_validation.run(SimpleNamespace(check=lambda: None), snapshot(), provider=provider)
    kept = result["output"]["issues"][0]
    assert result["model_calls"] == 1 and kept["severity"] == "warning"
    assert all(c["quote"] != "invented" for c in kept["citations"])


def test_agent_prompt_and_drift_skip():
    seen = []
    class Provider:
        def generate(self, snap, messages, context):
            seen.append(messages); return json.dumps(next(values))
    values = iter([{"issues": [issue()]}])
    result = quality_validation.run(SimpleNamespace(check=lambda: None), snapshot(), provider=Provider())
    assert result["model_calls"] == 1 and result["output"]["issues"][0]["rule_id"] == 7
    prompt = seen[0][1]["content"]
    assert '"2026-12-08"' in prompt and "Do you have 3+ years?" in prompt and "all_conditions_confirmed" not in prompt
    assert len(seen)==1
    drift = QualityIssue(kind="version_mismatch", severity="critical", summary="Configuration changed.")
    skipped = quality_validation.run(SimpleNamespace(check=lambda: None), snapshot(checks=[drift]), provider=None)
    assert skipped == {"output": {"issues": []}, "model_calls": 0}
    # An issue of no known kind is dropped, not a reason to fail the check.
    values = iter([{"issues": [{"kind": "nope"}]}])
    assert quality_validation.run(SimpleNamespace(check=lambda: None), snapshot(), provider=Provider()) == {"output": {"issues": []}, "model_calls": 1}
    # An unreadable reply twice fails after its one retry.
    values = iter(["not json"] * 3)
    Provider.generate = lambda self, snap, messages, context: (seen.append(messages), next(values))[1]
    with pytest.raises(ProviderError) as failure:
        quality_validation.run(SimpleNamespace(check=lambda: None), snapshot(), provider=Provider())
    assert failure.value.calls == 2
