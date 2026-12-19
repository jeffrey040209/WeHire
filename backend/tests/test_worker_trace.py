"""Worker terminal trace: level resolution and the summary/full content boundary."""
import io
import logging
from contextlib import contextmanager
from types import SimpleNamespace

from app.core.config import Settings
from app.workers import trace as trace_module
from app.workers.trace import Trace

SECRET = "Jane Doe led payments migration at Acme"


def settings(**values):
    return Settings(_env_file=None, database_url="postgresql+psycopg://u:p@h/d", **values)


def test_trace_level_defaults_and_production_guard():
    assert settings(app_env="development").trace_level == "summary"
    assert settings(app_env="test").trace_level == "off"
    assert settings(app_env="production").trace_level == "off"
    assert settings(app_env="production", pipeline_trace="full").trace_level == "summary"
    assert settings(app_env="development", pipeline_trace="").trace_level == "summary"
    assert settings(app_env="development", pipeline_trace="off").trace_level == "off"
    assert Trace.begin(SimpleNamespace(), None, None) is None


@contextmanager
def fake_sessions():
    yield SimpleNamespace(get=lambda model, i: SimpleNamespace(application_id=67, vacancy_id=38, max_attempts=2),
        execute=lambda *a: SimpleNamespace(all=lambda: [(605, "resume.validate")]))


def run(level):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    trace_module._log.addHandler(handler)
    try:
        lease = SimpleNamespace(job_id=604, attempt=1, task_type="resume.recommend",
            payload={"configuration_id": 38, "calculation": {"final_total": "45.63"}, "eligibility": {"current": {"state": "met"}},
                "evidence_text": SECRET})
        t = Trace.begin(SimpleNamespace(trace_level=level), fake_sessions, lease)
        t.call_started("recommendation", "kimi-k3.1-pro", 1)
        t.call_response({"returned_model": "kimi-k3.1-pro", "input_tokens": 4210, "output_tokens": 812})
        t.call_reply({"choices": [{"message": {"content": SECRET}}]})
        t.call_finished("completed", "failed", "invalid_model_output", 13700, [{"type": "extra_forbidden", "path": ["gaps", 1, "note"]}])
        t.done({"output": {"category": "lower_match", "rationale": SECRET, "strengths": [], "gaps": [{"significance": "moderate"}],
            "lower_match_basis": [136]}, "model_calls": 1})
        t.failed("invalid_model_output", False, {"caused_by": {"exception_type": "ValidationError", "frames": [{"file": "app/agents/recommendation.py", "line": 121}]}})
    finally:
        trace_module._log.removeHandler(handler)
    return stream.getvalue()


def test_summary_trace_shows_structure_but_never_candidate_text():
    out = run("summary")
    assert SECRET not in out
    for expected in ("[3/4] resume.recommend", "job 604", "application 67", "final_total 45.63", "eligibility met",
            "kimi-k3.1-pro", "4,210 in", "validation failed", "extra_forbidden", "gaps[1].note",
            "lower_match", "basis [136]", "resume.validate (job 605)", "ValidationError", "no retry", "text("):
        assert expected in out, expected


def test_full_trace_adds_content_for_local_debugging():
    out = run("full")
    assert SECRET in out and "raw reply" in out


def test_summary_masks_digit_runs_but_shows_scores():
    from app.workers.trace import compact
    assert compact("phone", "0120000000", False) == "text(10)"
    assert compact("final_total", "45.63", False) == "45.63"
