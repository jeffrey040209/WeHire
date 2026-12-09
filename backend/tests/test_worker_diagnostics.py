"""Worker failure diagnostics expose useful code locations without sensitive values."""
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import json
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError
from app.core.config import Settings
from app.workers import diagnostics, process_jobs

SECRET = "private-resume-and-password-value"


def lease():
    return SimpleNamespace(job_id=152, attempt=2, task_type="salary.research", payload={"private": SECRET},
        deadline=datetime.now(UTC)+timedelta(seconds=30), token=SECRET)


def error_at_app_location(error):
    namespace = {}
    source = "def save_result(error):\n    private_payload = '" + SECRET + "'\n    raise error\n"
    exec(compile(source, str(diagnostics.APP_ROOT/'services'/'salary.py'), 'exec'), namespace)
    try:
        namespace['save_result'](error)
    except Exception as caught:
        return caught


@pytest.mark.parametrize('error', [ValueError(SECRET), TypeError(SECRET), AttributeError(SECRET),
    KeyError(SECRET), RuntimeError(SECRET)])
def test_diagnostic_has_locations_not_values(error):
    result=diagnostics.execution_diagnostic(lease(),error_at_app_location(error))
    assert result['job_id']==152 and result['attempt']==2
    assert result['exception_type']==type(error).__name__
    assert result['frames'][-1]=={'file':'app/services/salary.py','function':'save_result','line':3}
    assert SECRET not in json.dumps(result)
    assert str(diagnostics.APP_ROOT) not in json.dumps(result)
    assert 'reason_code' not in result


def test_database_error_keeps_sqlstate_without_statement_parameters_or_message():
    class DriverError(Exception):
        sqlstate='23514'
    error=IntegrityError('INSERT INTO private_table VALUES (:secret)', {'secret':SECRET}, DriverError(SECRET))
    result=diagnostics.execution_diagnostic(lease(),error_at_app_location(error))
    assert result['sqlstate']=='23514' and result['exception_type']=='IntegrityError'
    assert SECRET not in json.dumps(result) and 'private_table' not in json.dumps(result)


def test_static_reason_codes_only_and_bounded_stack():
    value=diagnostics.execution_diagnostic(lease(),error_at_app_location(ValueError('Salary source changed')))
    assert value['reason_code']=='salary_source_changed'
    namespace={}
    exec(compile('def recurse(n):\n    if n: return recurse(n-1)\n    raise RuntimeError("'+SECRET+'")\n',
        str(diagnostics.APP_ROOT/'services'/'salary.py'),'exec'),namespace)
    try: namespace['recurse'](25)
    except RuntimeError as error: result=diagnostics.execution_diagnostic(lease(),error)
    assert len(result['frames'])==12 and result['frames_truncated']
    assert SECRET not in json.dumps(result)


@pytest.mark.parametrize('completion_failure', [False, True])
def test_worker_logs_handler_and_completion_failures_without_changing_retries(monkeypatch,caplog,completion_failure):
    monkeypatch.setattr(process_jobs,'get_settings',lambda:Settings(_env_file=None))
    monkeypatch.setattr(process_jobs,'Recorder',lambda *_:None)
    monkeypatch.setattr(process_jobs.Worker,'renew',lambda *_:None)
    def explode(*args): raise error_at_app_location(ValueError(SECRET))
    task=SimpleNamespace(payload_schema=SimpleNamespace(model_validate=lambda payload:payload),
        execute=(lambda *_:{'result':'synthetic'}) if completion_failure else explode)
    monkeypatch.setitem(process_jobs.TASKS,'salary.research',task)
    monkeypatch.setattr(process_jobs.jobs,'complete',explode)
    @contextmanager
    def sessions(): yield SimpleNamespace(commit=lambda:pytest.fail('Failure must not commit a result'))
    worker=process_jobs.Worker(sessions=sessions)
    failures=[]
    monkeypatch.setattr(worker,'fail',lambda *args,**kwargs:failures.append((args,kwargs)))
    with caplog.at_level('ERROR',logger='wehire.worker'): worker.execute(lease())
    record=next(row for row in caplog.records if row.name=='wehire.worker')
    result=json.loads(record.getMessage().split('diagnostics=',1)[1])
    assert result['exception_type']=='ValueError' and result['job_id']==152
    assert result['frames'][-1]['file']=='app/services/salary.py'
    assert record.exc_info is None and SECRET not in caplog.text
    assert failures[0][0][1]=='execution_failed' and set(failures[0][1])=={'error'}


def test_unknown_exception_names_and_string_formatting_are_not_exposed():
    def unsafe_string(self):
        pytest.fail('Diagnostics must never format exception text')
    custom = type(SECRET, (Exception,), {'__str__': unsafe_string, '__repr__': unsafe_string})
    result = diagnostics.execution_diagnostic(lease(), error_at_app_location(custom(SECRET)))
    assert result['exception_type'] == 'UnexpectedError'
    assert SECRET not in json.dumps(result)
