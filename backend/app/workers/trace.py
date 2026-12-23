"""Developer terminal trace of each worker job: stage, input, AI calls, output and outcome.

PIPELINE_TRACE=summary (the development default) prints ids, counts, scores, categories and
validation codes only, never resume text or model prose. PIPELINE_TRACE=full also prints truncated
inputs, outputs and raw model replies for local debugging; it is refused in production. Tracing is
best effort: any error inside it is swallowed so it can never change a job's outcome.

Watch it with:  docker compose logs -f worker
"""
import json
import logging
import os
import re
import sys
import time
from decimal import Decimal

from sqlalchemy import select

from app.models import ProcessingJob
from app.services.llm_calls import Recorder, response_metadata

PIPELINE = ("resume.extract", "resume.match", "resume.recommend", "resume.validate")
LABELS = {"resume.extract": "Extracting evidence", "resume.match": "Scoring against scorecard", "resume.compare": "Scoring against another level",
    "resume.recommend": "Writing recommendation", "resume.validate": "Quality check",
    "candidate.index": "Indexing for search"}
# String values shown even in summary mode: enums, codes and identifiers, never free text.
SAFE_KEYS = frozenset({"category", "status", "state", "significance", "severity", "kind", "model", "provider",
    "returned_model", "task_type", "stage", "file_type", "parser_version", "rerun_target", "currency", "period",
    "today", "mode", "route"})
WIDTH = 112
FULL_LINES = 80

_log = logging.getLogger("wehire.trace")
if not _log.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(_handler)
    _log.setLevel(logging.INFO)
    _log.propagate = False

_COLOR = not os.environ.get("NO_COLOR")
def _c(code, text): return f"\033[{code}m{text}\033[0m" if _COLOR else text
dim = lambda t: _c("2", t)
bold = lambda t: _c("1", t)
green = lambda t: _c("32", t)
red = lambda t: _c("31", t)
yellow = lambda t: _c("33", t)
violet = lambda t: _c("35", t)


# Scores arrive as decimal strings. Long digit runs (phone numbers, IDs in text) stay masked.
_NUMBER = re.compile(r"-?(\d{1,4}|\d{1,6}\.\d{1,4})")


def _scalar(key, value, full):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float, Decimal)):
        return f"{value:g}" if isinstance(value, float) else str(value)
    if isinstance(value, str):
        if full:
            return json.dumps(value if len(value) <= 90 else value[:90] + "…", ensure_ascii=False)
        if (key in SAFE_KEYS or str(key).endswith("_id")) and len(value) <= 60 or _NUMBER.fullmatch(value):
            return value
        return f"text({len(value)})"
    return None


def compact(key, value, full, depth=0):
    """One-line shape of a value: scalars, [n] for lists, {k v, …} for small dicts."""
    shown = _scalar(key, value, full)
    if shown is not None:
        return shown
    if isinstance(value, (list, tuple)):
        return f"[{len(value)}]"
    if isinstance(value, dict):
        if depth >= 1 or len(value) > 6:
            return f"{{{len(value)} keys}}"
        return "{" + ", ".join(f"{k} {compact(k, v, full, depth + 1)}" for k, v in value.items()) + "}"
    return type(value).__name__


def wrap(parts, indent):
    """Join "key value" parts with dots, wrapping at WIDTH."""
    lines, line = [], ""
    for part in parts:
        candidate = f"{line} · {part}" if line else part
        if line and len(candidate) > WIDTH - indent:
            lines.append(line); line = part
        else:
            line = candidate
    return lines + ([line] if line else [])


def dump(value):
    """Pretty JSON for full mode, with long strings and lists cut."""
    def cut(item):
        if isinstance(item, dict):
            return {k: cut(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [cut(v) for v in item[:6]] + ([f"… +{len(item) - 6} more"] if len(item) > 6 else [])
        if isinstance(item, str) and len(item) > 300:
            return item[:300] + f"… (+{len(item) - 300} chars)"
        return item
    lines = json.dumps(cut(value), indent=2, ensure_ascii=False, default=str).splitlines()
    return lines[:FULL_LINES] + ([f"… +{len(lines) - FULL_LINES} more lines"] if len(lines) > FULL_LINES else [])


def highlights(task_type, data):
    """Task-aware one-liners for the screening pipeline (summary-safe)."""
    out = (data or {}).get("output") if isinstance(data, dict) else None
    if task_type == "resume.match" and isinstance(out, dict):
        ratings = [f"c{r.get('criterion_id')}={r.get('rating'):g}" for r in out.get("criteria", []) if isinstance(r.get("rating"), (int, float))]
        return [f"ratings {' '.join(ratings)}"] if ratings else []
    if task_type == "resume.recommend" and isinstance(out, dict):
        gaps = {}
        for gap in out.get("gaps", []):
            gaps[gap.get("significance")] = gaps.get(gap.get("significance"), 0) + 1
        line = f"category {bold(str(out.get('category')))} · strengths [{len(out.get('strengths', []))}] · gaps [{len(out.get('gaps', []))}]"
        if gaps:
            line += " (" + ", ".join(f"{k} {v}" for k, v in gaps.items()) + ")"
        if out.get("lower_match_basis"):
            line += f" · basis {out['lower_match_basis']}"
        return [line]
    if task_type == "resume.validate" and isinstance(out, dict):
        issues = out.get("issues", [])
        if not issues:
            return [green("no issues")]
        return [f"issues [{len(issues)}]: " + ", ".join(f"{i.get('severity')} {i.get('kind')}" + (f" c{i['criterion_id']}" if i.get("criterion_id") else "") for i in issues)]
    return []


def input_highlights(task_type, payload):
    if not isinstance(payload, dict):
        return []
    parts = []
    calc = payload.get("calculation")
    if isinstance(calc, dict) and calc.get("final_total") is not None:
        parts.append(f"final_total {calc['final_total']}")
    elig = payload.get("eligibility")
    if isinstance(elig, dict) and isinstance(elig.get("current"), dict):
        parts.append(f"eligibility {elig['current'].get('state')}")
    rec = payload.get("recommendation")
    if isinstance(rec, dict) and rec.get("category"):
        parts.append(f"recommendation {rec['category']}")
    if payload.get("quality_feedback") not in (None, "", "none"):
        parts.append(yellow("quality rerun with feedback"))
    return [" · ".join(parts)] if parts else []


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,39}")


def issues(errors):
    """(type, path) pairs from validation errors. Paths keep indexes and identifier-like field names
    (schema keys, or a key the model invented); anything else is masked. Values are never read."""
    result = []
    for item in (errors if isinstance(errors, list) else [])[:20]:
        if not isinstance(item, dict):
            continue
        kind = item.get("type") if isinstance(item.get("type"), str) and _NAME.fullmatch(item["type"]) else "invalid"
        parts = item.get("path") or item.get("loc") or []
        path = "".join(f"[{p}]" if type(p) is int else f".{p}" if isinstance(p, str) and _NAME.fullmatch(p) else ".?"
            for p in parts[:12]).lstrip(".")
        result.append((kind, path))
    return result


class Trace:
    """One job's trace block. Every public method is safe to call and never raises."""

    def __init__(self, level, sessions, lease):
        self.level, self.full, self.sessions, self.lease = level, level == "full", sessions, lease
        self.started = time.monotonic()
        self.job = None

    @classmethod
    def begin(cls, settings, sessions, lease):
        level = getattr(settings, "trace_level", "off")
        if level == "off":
            return None
        trace = cls(level, sessions, lease)
        trace._safe(trace._header)
        return trace

    def _safe(self, fn, *args):
        try:
            fn(*args)
        except Exception:  # noqa: BLE001 - tracing must never affect the job
            pass

    def line(self, text="", indent=0):
        _log.info("%s %s%s", violet("│"), " " * indent, text)

    def _header(self):
        lease = self.lease
        with self.sessions() as db:
            job = db.get(ProcessingJob, lease.job_id)
            self.job = {"application_id": job.application_id, "vacancy_id": job.vacancy_id, "max_attempts": job.max_attempts} if job else {}
        step = f"[{PIPELINE.index(lease.task_type) + 1}/{len(PIPELINE)}] " if lease.task_type in PIPELINE else ""
        where = " · ".join(f"{k.removesuffix('_id')} {v}" for k, v in (("application_id", self.job.get("application_id")), ("vacancy_id", self.job.get("vacancy_id"))) if v)
        title = f"{step}{lease.task_type}" + (f"  {dim(LABELS[lease.task_type])}" if lease.task_type in LABELS else "")
        _log.info("")
        _log.info("%s %s", violet("┌─"), bold(title))
        self.line(dim(" · ".join(filter(None, [f"job {lease.job_id}", where, f"attempt {lease.attempt}/{self.job.get('max_attempts', '?')}", f"trace {self.level}"]))))
        self._block("input", lease.task_type, lease.payload, input_highlights(lease.task_type, lease.payload))

    def _block(self, label, task_type, value, extra):
        self.line(bold(label))
        for text in extra:
            self.line(text, 2)
        if self.full:
            for text in dump(value):
                self.line(dim(text), 2)
        elif isinstance(value, dict):
            for text in wrap([f"{k} {compact(k, v, False)}" for k, v in value.items()], 4):
                self.line(dim(text), 2)

    # --- AI calls (fed by TracedRecorder) ---
    def call_started(self, agent, model, number):
        self.line(f"{violet('▸')} AI {bold(agent)} #{number} · {_model_shown(model)} …")

    def call_response(self, meta):
        tokens = [f"{meta[k]:,} {n}" for k, n in (("input_tokens", "in"), ("output_tokens", "out")) if meta.get(k) is not None]
        returned = meta.get("returned_model")
        self.line(dim(" · ".join(filter(None, [f"reply from {returned}" if returned else "reply received", " / ".join(tokens)]))), 2)

    def call_finished(self, status, validation, error_code, duration_ms, errors):
        took = f"{duration_ms / 1000:.1f}s" if isinstance(duration_ms, (int, float)) else ""
        if validation == "passed":
            self.line(green(f"✓ valid output {took}".strip()), 2)
        elif validation == "failed":
            self.line(red(f"✗ validation failed {took}".strip()) + (f" · {error_code}" if error_code else ""), 2)
            for kind, path in issues(errors):
                self.line(red(f"  {kind}") + (dim(f" at {path}") if path else ""), 2)
        else:
            self.line(yellow(f"! call {status} {took}".strip()) + (f" · {error_code}" if error_code else ""), 2)

    def call_reply(self, response):
        if not self.full or not isinstance(response, dict):
            return
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return
        if isinstance(content, str):
            self.line(dim("raw reply:"), 2)
            for text in content[:1500].splitlines()[:30]:
                self.line(dim(text), 4)
            if len(content) > 1500:
                self.line(dim(f"… +{len(content) - 1500} chars"), 4)

    # --- outcome ---
    def done(self, data):
        self._safe(self._done, data)

    def _done(self, data):
        self._block("output", self.lease.task_type, data, highlights(self.lease.task_type, data))
        nxt = self._next()
        _log.info("%s %s%s", violet("└─"), green(f"✓ succeeded in {self._took()}"), f"  {dim('→ next')} {nxt}" if nxt else "")

    def failed(self, code, retry, diagnostic=None):
        self._safe(self._failed, code, retry, diagnostic)

    def _failed(self, code, retry, diagnostic):
        cause = (diagnostic or {}).get("caused_by") or {}
        detail = diagnostic.get("detail") if isinstance(diagnostic, dict) else None
        if cause.get("exception_type"):
            frame = (cause.get("frames") or [{}])[-1]
            self.line(dim(f"cause {cause['exception_type']} at {frame.get('file')}:{frame.get('line')}"), 2)
        if isinstance(detail, str):
            self.line(dim(f"detail {detail}"), 2)
        _log.info("%s %s", violet("└─"), red(f"✗ failed: {code} after {self._took()}") + dim(" · will retry" if retry else " · no retry"))

    def note(self, text):
        self._safe(lambda: _log.info("%s %s", violet("└─"), yellow(text)))

    def _took(self):
        return f"{time.monotonic() - self.started:.1f}s"

    def _next(self):
        app = (self.job or {}).get("application_id")
        if not app:
            return ""
        with self.sessions() as db:
            rows = db.execute(select(ProcessingJob.id, ProcessingJob.task_type).where(
                ProcessingJob.application_id == app, ProcessingJob.id > self.lease.job_id).order_by(ProcessingJob.id).limit(3)).all()
        return ", ".join(f"{t} (job {i})" for i, t in rows)


def _model_shown(model):
    """'auto → <model>' with LLM_MODEL=auto (or a configured model the endpoint does not serve): the model the
    request is about to use. The endpoint's model list is cached, so this sends no extra request; when the list
    cannot be read, the configured name is shown as it is."""
    from app.agents.model_client import resolve_model
    from app.core.config import get_settings
    try:
        chosen = resolve_model(get_settings(), model)
    except Exception:
        return model
    return f"{model} → {chosen}" if chosen and chosen != model else model


class TracedRecorder(Recorder):
    """The normal call recorder, also echoing each AI call to the trace."""

    def __init__(self, sessions, lease, trace):
        super().__init__(sessions, lease)
        self.trace, self.numbers = trace, {}

    def start(self, snapshot, number, parent_id=None, *, agent_name="scorecard_drafting", purpose=None):
        identifier = super().start(snapshot, number, parent_id, agent_name=agent_name, purpose=purpose)
        self.trace._safe(self.trace.call_started, agent_name, getattr(snapshot, "model", "?"), number)
        return identifier

    def response(self, identifier, data, header_request_id=None):
        super().response(identifier, data, header_request_id)
        self.trace._safe(self.trace.call_response, response_metadata(data, header_request_id))

    def payload(self, identifier, request, response, http_status=None, error=None):
        try:
            super().payload(identifier, request, response, http_status, error)
        finally:
            self.trace._safe(self.trace.call_reply, response)

    def finish(self, identifier, status, validation, error_code, duration_ms, *, validation_errors=None, error_detail=None):
        super().finish(identifier, status, validation, error_code, duration_ms,
            validation_errors=validation_errors, error_detail=error_detail)
        self.trace._safe(self.trace.call_finished, status, validation, error_code, duration_ms, validation_errors)
