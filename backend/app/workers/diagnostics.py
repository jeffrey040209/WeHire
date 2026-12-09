"""Value-free worker diagnostics: code locations, never exception text or traceback locals."""
from pathlib import Path
import re

APP_ROOT = Path(__file__).resolve().parents[1]
MAX_FRAMES = 12
EXCEPTION_TYPES = frozenset({
    "ValueError", "TypeError", "AttributeError", "KeyError", "IndexError", "RuntimeError",
    "AssertionError", "ImportError", "ModuleNotFoundError", "NameError", "UnboundLocalError",
    "ZeroDivisionError", "OverflowError", "ArithmeticError", "InvalidOperation", "OSError",
    "FileNotFoundError", "PermissionError", "TimeoutError", "ConnectionError", "MemoryError",
    "RecursionError", "ValidationError", "SQLAlchemyError", "DBAPIError", "DatabaseError",
    "IntegrityError", "OperationalError", "ProgrammingError", "DataError", "StatementError",
    "InvalidRequestError", "PendingRollbackError", "ResourceClosedError", "DisconnectionError",
})
# Only known, static business-validation messages may become diagnostic codes.
REASONS = {
    "Research provenance mismatch": "salary_provenance_mismatch",
    "Unknown or duplicate salary source": "salary_source_identity_mismatch",
    "Salary source changed": "salary_source_changed",
    "missing_salary_proposal": "missing_salary_proposal",
    "proposal_unit_mismatch": "proposal_unit_mismatch",
    "unsupported_proposal_source": "unsupported_proposal_source",
    "insufficient_proposal_sources": "insufficient_proposal_sources",
}


CAUSE_FRAMES = 4
# Codes/details on the app's own exception classes are code-controlled identifiers.
CODE = re.compile(r"[a-z][a-z0-9_]{0,59}")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}")


def _frames(error):
    frames = []
    trace = error.__traceback__
    while trace is not None:
        code = trace.tb_frame.f_code
        try:
            relative = Path(code.co_filename).resolve().relative_to(APP_ROOT)
        except (OSError, ValueError):
            pass  # Exclude machine paths, third-party source and dynamically named external files.
        else:
            if relative.suffix == ".py" and re.fullmatch(r"[A-Za-z0-9_./-]{1,200}", relative.as_posix()):
                name = code.co_name
                frames.append({
                    "file": "app/" + relative.as_posix(),
                    "function": name if NAME.fullmatch(name) else "anonymous",
                    "line": trace.tb_lineno,
                })
        trace = trace.tb_next
    return frames


def _own(error):
    module = type(error).__module__
    return isinstance(module, str) and (module == "app" or module.startswith("app."))


def describe(error, *, frame_limit=MAX_FRAMES, cause=True):
    """Value-free description of one exception: class, allowlisted codes, app code locations and
    (one level of) the exception it was raised from. Never calls str/repr or formats tracebacks."""
    frames = _frames(error)
    name = type(error).__name__
    known = name in EXCEPTION_TYPES or (_own(error) and NAME.fullmatch(name))
    result = {
        "exception_type": name if known else "UnexpectedError",
        "frames": frames[-frame_limit:],
        "frames_truncated": len(frames) > frame_limit,
    }
    # SQLSTATE is a standard five-character classification; never log SQL/driver error text.
    if name in {"IntegrityError", "OperationalError", "ProgrammingError", "DataError", "DBAPIError", "DatabaseError", "StatementError"}:
        state = getattr(getattr(error, "orig", None), "sqlstate", None)
        if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state):
            result["sqlstate"] = state
    if type(error) is ValueError and len(error.args) == 1 and type(error.args[0]) is str:
        reason = REASONS.get(error.args[0])
        if reason:
            result["reason_code"] = reason
    if _own(error):
        # Instance attributes only (no properties/__getattr__): e.g. ProviderError.code/.detail.
        attributes = vars(error)
        for key in ("code", "detail"):
            value = attributes.get(key)
            if type(value) is str and CODE.fullmatch(value):
                result[key] = value
        if type(attributes.get("retry")) is bool:
            result["retry"] = attributes["retry"]
    # Agents re-raise a generic error "from None"; __context__ still holds the original failure.
    origin = error.__cause__ or error.__context__
    if cause and origin is not None and origin is not error:
        result["caused_by"] = describe(origin, frame_limit=CAUSE_FRAMES, cause=False)
    return result


def execution_diagnostic(lease, error):
    """Inspect traceback metadata only. Do not call str/repr(error), format_exc or exc_info."""
    return {
        "event": "job.execution_failed",
        "job_id": lease.job_id,
        "task_type": lease.task_type,
        "attempt": lease.attempt,
        **describe(error),
    }


def attempt_diagnostic(code, retry, error=None):
    """Persisted with the job's failure/retry audit event, so it survives worker restarts."""
    result = {"failure_code": code, "retry_requested": bool(retry)}
    if error is not None:
        result.update(describe(error))
    return result
