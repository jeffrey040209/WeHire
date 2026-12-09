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


def execution_diagnostic(lease, error):
    """Inspect traceback metadata only. Do not call str/repr(error), format_exc or exc_info."""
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
                    "function": name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", name) else "anonymous",
                    "line": trace.tb_lineno,
                })
        trace = trace.tb_next
    name = type(error).__name__
    result = {
        "event": "job.execution_failed",
        "job_id": lease.job_id,
        "task_type": lease.task_type,
        "attempt": lease.attempt,
        "exception_type": name if name in EXCEPTION_TYPES else "UnexpectedError",
        "frames": frames[-MAX_FRAMES:],
        "frames_truncated": len(frames) > MAX_FRAMES,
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
    return result
