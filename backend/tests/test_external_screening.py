"""External intake API isolation, idempotency and existing screening integration; no live providers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace
from sqlalchemy import func, select
from pydantic import ValidationError, SecretStr
import pytest
from test_auth import harness, ORIGIN
from test_vacancies import created, brief, scorecard, seed_scorecard, headers
from test_scorecards import output
from app.agents import model_client
from app.models import RecruitmentRun, LLMCall, Application, ProcessingJob, ExternalResumeReceipt, VacancyConfiguration, ScreeningDecision
from test_jobs_postgresql import queue
from test_admin_concurrency import isolated_admin_engine
from test_evidence_postgresql import mock
from test_evidence import output as evidence_output
from test_matching_postgresql import response
from test_documents import text_pdf
from app.crud import jobs as job_store
from app.crud.administration import archive_record
from app.workers.process_jobs import Worker
from app.schemas.matching import MatchingSnapshot
from app.schemas.vacancy import CreateVacancyInput
from app.schemas.scorecard import ExternalProposal
from app.prompts.scorecard_drafting import system_prompt
from app.schemas.external_screening import StartScreening
from app.services import evidence, matching, review, quality, discovery, external_screening, documents, vacancies, eligibility, application_completion, recruitment_pipeline, candidate_vacancies, external_screening as service
from app.services.jobs import JobError


def prepare(h):
    vacancy, version, head = created(h, {**brief(), "is_external": True})
    seed_scorecard(h.db, vacancy['id'], version['id'], h.users['hr'].id, {**scorecard(), "mandatory_rules": []})
    config = h.db.get(VacancyConfiguration, version['id'])
    vacancies.approve(h.db, vacancies.scoped(h.db, vacancy['id'], h.users['hr'].id), config, config.revision, h.users['hr'].id)
    return vacancy, config, head


def test_mode_rules_and_candidate_isolation(harness):
    h = harness
    vacancy, config, head = prepare(h)
    assert vacancy['is_external'] is True
    assert candidate_vacancies.listing(h.db, '', 100, 0)['total'] == 0
    with pytest.raises(candidate_vacancies.CandidateVacancyError): candidate_vacancies.detail(h.db, vacancy['id'])
    h.login('bob')
    with pytest.raises(candidate_vacancies.CandidateVacancyError):
        candidate_vacancies.apply(h.db, SimpleNamespace(user=h.users['bob']), vacancy['id'])
    assert h.client.get(f"/staff/vacancies/{vacancy['id']}/external-screening").status_code == 403
    head = headers(h)
    update = h.client.put(f"/staff/vacancies/{vacancy['id']}/versions/{config.id}", headers=head,
        json={**brief(), 'revision': config.revision, 'is_external':False})
    assert update.status_code == 422


def test_upload_does_not_start_jobs_replays_and_scope(harness, monkeypatch):
    h = harness; vacancy, config, head = prepare(h)
    monkeypatch.setattr(documents, 'validate', lambda data, name: 'pdf')
    monkeypatch.setattr(documents, 'extract_text', lambda data, kind: {'text':'Synthetic resume', 'status':'extracted', 'truncated':False})
    url = f"/staff/vacancies/{vacancy['id']}/external-screening"
    assert h.client.post(url+'/uploads', files={'file':('resume.pdf',b'fake')}, headers={'Origin':ORIGIN, 'Idempotency-Key':'upload-one'}).status_code == 403
    uploaded = h.client.post(url+'/uploads', files={'file':('resume.pdf',b'fake')}, headers={**head, 'Idempotency-Key':'upload-one'})
    assert uploaded.status_code == 201, uploaded.text
    app_id = uploaded.json()['application_id']
    application = h.db.get(Application, app_id)
    assert application.candidate_user_id is None and application.external_name == 'resume'
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.application_id==app_id)) == 0
    replay = h.client.post(url+'/uploads', files={'file':('resume.pdf',b'fake')}, headers={**head, 'Idempotency-Key':'another-key'})
    assert replay.json()['application_id'] == app_id and replay.json()['replayed']
    assert h.db.scalar(select(func.count()).select_from(ExternalResumeReceipt)) == 1
    assert uploaded.json()['document']['original_filename'] == 'resume.pdf'
    completion = application_completion.status(h.db, app_id)
    assert completion['complete'] and completion['received'] == {'resume': True} and completion['missing'] == []
    # DISC/IQ completed through an assessment link show as received but are never required.
    with monkeypatch.context() as patch:
        patch.setattr(application_completion.disc, 'submission', lambda db, application_id: SimpleNamespace(id=1))
        patch.setattr(application_completion.disc, 'report', lambda db, submission_id: SimpleNamespace(commentary={'overview': 'x'}, job_id=None))
        completion = application_completion.status(h.db, app_id)
        assert completion['received'] == {'resume': True, 'disc': True} and completion['processing'] == {'disc': 'succeeded'}
        assert completion['complete'] and completion['missing'] == []
    assert eligibility.staff(h.db, app_id, h.users['hr'].id)['current']['state'] == 'no_mandatory_checks'
    assert h.client.get(f"/staff/vacancies/{vacancy['id']}/applications").json()['items'][0]['candidate_email'] == 'resume'
    assert h.client.get(url).json()['items'][0]['progress'] is None
    headers(h, 'manager')
    assert h.client.get(url).status_code == 404
    headers(h, 'bob')
    assert h.client.get(f'/applications/{app_id}/resumes').status_code == 404


def test_a_different_resume_with_a_name_in_the_list_is_kept_with_a_number(harness, monkeypatch):
    h = harness; vacancy, config, head = prepare(h)
    monkeypatch.setattr(documents, 'validate', lambda data, name: 'pdf')
    monkeypatch.setattr(documents, 'extract_text', lambda data, kind: {'text':'Synthetic resume', 'status':'extracted', 'truncated':False})
    url = f"/staff/vacancies/{vacancy['id']}/external-screening/uploads"
    names = []
    for n, (name, data) in enumerate([('CV.pdf', b'first'), ('cv.PDF', b'second'), ('CV.pdf', b'third'), ('CV.pdf', b'first')]):
        sent = h.client.post(url, files={'file': (name, data)}, headers={**head, 'Idempotency-Key': f'numbered-{n}'})
        assert sent.status_code == 201, sent.text
        names.append((sent.json()['document']['original_filename'], sent.json()['replayed']))
    # Different contents get the next free number; the identical first file is matched, not added again.
    assert names == [('CV.pdf', False), ('cv (1).PDF', False), ('CV (2).pdf', False), ('CV.pdf', True)]
    assert h.db.scalar(select(func.count()).select_from(ExternalResumeReceipt)) == 3


def test_same_resume_can_be_uploaded_again_after_archiving(harness, monkeypatch):
    h = harness
    vacancy, _, head = prepare(h)
    monkeypatch.setattr(documents, "validate", lambda data, name: "pdf")
    monkeypatch.setattr(documents, "extract_text", lambda data, kind: {
        "text": "Synthetic resume", "status": "extracted", "truncated": False,
    })
    url = f"/staff/vacancies/{vacancy['id']}/external-screening"

    def upload(key, name):
        return h.client.post(url + "/uploads", files={"file": (name, b"same PDF")},
                             headers={**head, "Idempotency-Key": key})

    first = upload("original-upload", "resume.pdf")
    assert first.status_code == 201, first.text
    original_id = first.json()["application_id"]
    archive_record(h.db, h.db.get(Application, original_id))
    h.db.commit()

    assert upload("original-upload", "resume.pdf").status_code == 409
    fresh = upload("intentional-reupload", "resume.pdf")
    assert fresh.status_code == 201, fresh.text
    new_id = fresh.json()["application_id"]
    assert new_id != original_id and fresh.json()["replayed"] is False
    assert upload("original-upload", "resume.pdf").status_code == 409

    duplicate = upload("active-duplicate", "renamed.pdf")
    assert duplicate.status_code == 201, duplicate.text
    assert duplicate.json()["application_id"] == new_id
    assert duplicate.json()["replayed"] is True
    listing = h.client.get(url).json()["items"]
    assert [item["application_id"] for item in listing] == [new_id]
    assert listing[0]["progress"] is None


def test_start_is_explicit_scoped_and_idempotent(harness, monkeypatch):
    h = harness; vacancy, config, head = prepare(h)
    auth = SimpleNamespace(user=h.users['hr'], roles=frozenset({'hr'}))
    result = external_screening.upload(h.db, vacancy['id'], auth, 'test-upload', 'resume.pdf', b'fake', 'pdf', {'text':None,'status':'extraction_failed','truncated':False})
    app_id = result['application_id']; calls=[]
    monkeypatch.setattr(recruitment_pipeline, 'enabled', lambda: True)
    monkeypatch.setattr(recruitment_pipeline, 'advance', lambda db, run: calls.append(run.id))
    request = StartScreening(application_ids=[app_id])
    external_screening.start(h.db, vacancy['id'], auth, request)
    external_screening.start(h.db, vacancy['id'], auth, request)
    assert len(calls) == 1
    with pytest.raises(documents.DocumentError):
        external_screening.start(h.db, vacancy['id'], auth, StartScreening(application_ids=[h.applications['carol'].id]))
    with pytest.raises(ValidationError): StartScreening(application_ids=list(range(1,22)))


def test_external_prompt_and_schema_do_not_generate_mandatory_rules(monkeypatch):
    # Dynamic contract is enforced independently of whether the provider follows instructions.
    assert 'empty list' in system_prompt(is_external=True)
    ExternalProposal.model_validate(output())
    with pytest.raises(ValidationError): ExternalProposal.model_validate({**output(), 'mandatory_rules':scorecard()['mandatory_rules']})


def test_external_worker_pipeline_and_accounting(queue, monkeypatch):
    q=queue
    q.settings.llm_api_key=SecretStr('synthetic-key')
    q.settings.recruitment_automation_enabled=True
    q.settings.demo_jobs_enabled=False
    for module in (recruitment_pipeline,evidence,matching,review,quality,model_client):
        monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    # This test seeds its own scorecard and only exercises screening.
    monkeypatch.setattr(recruitment_pipeline,'on_brief',lambda *args:None)
    monkeypatch.setattr(discovery,'on_approval',lambda *args:None)
    monkeypatch.setattr(recruitment_pipeline,'on_approval',lambda *args:None)
    with q.sessions() as db:
        auth=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
        v=vacancies.create(db,CreateVacancyInput(**{**brief(),'is_external':True}),q.user_id)
        vid=v['id'];cid=v['versions'][0]['id']
        seed_scorecard(db,vid,cid,q.user_id,{**scorecard(),'mandatory_rules':[]})
        config=db.get(VacancyConfiguration,cid)
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        item=external_screening.upload(db,vid,auth,'external-worker-001','resume.pdf',text_pdf(),'pdf',{'text':'Original preview','status':'extracted','truncated':False})
        aid=item['application_id']
        external_screening.start(db,vid,auth,StartScreening(application_ids=[aid]))
        rid=db.scalar(select(RecruitmentRun.id).where(RecruitmentRun.application_id==aid))
        assert review.view(db,auth,aid)['category']=='screening_in_progress'
    worker=Worker(sessions=q.sessions);worker.register()
    mock(monkeypatch,[evidence_output()]);assert worker.tick()
    with q.sessions() as db:
        stage=job_store.get(db,db.get(RecruitmentRun,rid).stage_job_id)
        assert stage.task_type=='resume.match'
        assert review.view(db,auth,aid)['category']=='screening_in_progress'
        snap=MatchingSnapshot.model_validate(stage.payload)
        listed=external_screening.listing(db,vid,auth)
        steps=listed["items"][0]["progress"]["steps"]
        assert listed["server_time"] and listed["items"][0]["progress"]["started_at"]
        assert [(s["stage"],s["status"]) for s in steps]==[("resume.extract","succeeded"),("resume.match","queued")]
        assert steps[0]["started_at"] and steps[0]["completed_at"] and steps[1]["completed_at"] is None
    mock(monkeypatch,[response(snap)]);assert worker.tick()
    with q.sessions() as db:
        row = external_screening.listing(db, vid, auth)["items"][0]
        assert row["screening_score"] is None
    mock(monkeypatch,[{'category':'standard_review','rationale':'Evidence supports staff review.','strengths':[],'gaps':[],'human_review_required':True}]);assert worker.tick()
    with q.sessions() as db:
        assert review.view(db,auth,aid)['category']=='screening_in_progress'
    mock(monkeypatch,[{'issues':[]}]);assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid)
        assert run.status=='ready',run.state
        assert review.view(db,auth,aid)['category']=='standard_review'
        row = external_screening.listing(db, vid, auth)["items"][0]
        assert row["progress"]["status"] == "ready" and "steps" not in row["progress"]
        assert row["screening_score"] == "75.00"
        calls=list(db.scalars(select(LLMCall)))
        assert len(calls)==4 and sum(row.total_tokens for row in calls)==500
        assert all(row.validation_status=='passed' for row in calls)
        assert db.scalar(select(func.count()).select_from(Application))==1


def test_concurrent_upload_and_start_create_one_record(queue, monkeypatch):
    q=queue
    monkeypatch.setattr(recruitment_pipeline,'on_brief',lambda *args:None)
    monkeypatch.setattr(discovery,'on_approval',lambda *args:None)
    monkeypatch.setattr(recruitment_pipeline,'on_approval',lambda *args:None)
    with q.sessions() as db:
        v=vacancies.create(db,CreateVacancyInput(**{**brief(),'is_external':True}),q.user_id)
        vid=v['id'];cid=v['versions'][0]['id']
        seed_scorecard(db,vid,cid,q.user_id,{**scorecard(),'mandatory_rules':[]})
        config=db.get(VacancyConfiguration,cid)
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
    def upload_once(index):
        with q.sessions() as db:
            auth=SimpleNamespace(user=job_store.user(db,q.user_id))
            return external_screening.upload(db,vid,auth,f'concurrent-upload-{index}','resume.pdf',b'synthetic','pdf',{'text':None,'status':'extraction_failed','truncated':False})['application_id']
    with ThreadPoolExecutor(max_workers=3) as pool: identifiers=list(pool.map(upload_once,range(3)))
    assert len(set(identifiers))==1
    monkeypatch.setattr(recruitment_pipeline,'enabled',lambda:True)
    monkeypatch.setattr(recruitment_pipeline,'advance',lambda *args:None)
    def start_once(_):
        with q.sessions() as db:
            external_screening.start(db,vid,SimpleNamespace(user=job_store.user(db,q.user_id)),StartScreening(application_ids=[identifiers[0]]))
    with ThreadPoolExecutor(max_workers=3) as pool: list(pool.map(start_once,range(3)))
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Application))==1
        assert db.scalar(select(func.count()).select_from(ExternalResumeReceipt))==1
        assert db.scalar(select(func.count()).select_from(RecruitmentRun))==1


def test_staff_can_remove_resumes_until_a_decision_is_saved(harness, monkeypatch):
    h = harness; vacancy, config, head = prepare(h)
    monkeypatch.setattr(documents, 'validate', lambda data, name: 'pdf')
    monkeypatch.setattr(documents, 'extract_text', lambda data, kind: {'text':'Synthetic resume', 'status':'extracted', 'truncated':False})
    url = f"/staff/vacancies/{vacancy['id']}/external-screening"
    keep = h.client.post(url+'/uploads', files={'file':('keep.pdf',b'keep')}, headers={**head, 'Idempotency-Key':'keep-one'}).json()['application_id']
    drop = h.client.post(url+'/uploads', files={'file':('drop.pdf',b'drop')}, headers={**head, 'Idempotency-Key':'drop-one'}).json()['application_id']
    assert h.client.post(f"{url}/{drop}/archive", headers={'Origin':ORIGIN}).status_code == 403  # CSRF required
    removed = h.client.post(f"{url}/{drop}/archive", headers=head)
    assert removed.status_code == 200, removed.text
    assert removed.json() == {'application_id': drop, 'removed': True}
    # Retained but hidden from the intake list and Applications; its receipt no longer blocks a re-upload.
    assert [item['application_id'] for item in h.client.get(url).json()['items']] == [keep]
    assert [item['application_id'] for item in h.client.get(f"/staff/vacancies/{vacancy['id']}/applications").json()['items']] == [keep]
    h.db.expire_all()
    archived = h.db.execute(select(Application).where(Application.id == drop).execution_options(include_deleted=True)).scalar_one()
    assert archived.deleted_at is not None
    assert h.db.scalar(select(func.count()).select_from(ExternalResumeReceipt).where(ExternalResumeReceipt.application_id == drop)) == 0
    assert h.client.post(f"{url}/{drop}/archive", headers=head).status_code == 404
    again = h.client.post(url+'/uploads', files={'file':('drop.pdf',b'drop')}, headers={**head, 'Idempotency-Key':'drop-again'})
    assert again.status_code == 201 and again.json()['application_id'] != drop
    # While screening runs the resume stays; once it has finished it can go, until staff save a decision.
    monkeypatch.setattr(recruitment_pipeline, 'enabled', lambda: True)
    monkeypatch.setattr(recruitment_pipeline, 'advance', lambda db, run: None)
    auth = SimpleNamespace(user=h.users['hr'], roles=frozenset({'hr'}))
    screened = again.json()['application_id']
    external_screening.start(h.db, vacancy['id'], auth, StartScreening(application_ids=[keep, screened]))
    busy = h.client.post(f"{url}/{keep}/archive", headers=head)
    assert busy.status_code == 409 and 'still running' in busy.json()['detail']
    for run in h.db.scalars(select(RecruitmentRun).where(RecruitmentRun.application_id.in_([keep, screened]))):
        run.status = 'ready'
    h.db.add(ScreeningDecision(application_id=keep, actor_id=h.users['hr'].id, outcome='hold', idempotency_key='decided', request_data={}))
    h.db.commit()
    decided = h.client.post(f"{url}/{keep}/archive", headers=head)
    assert decided.status_code == 409 and 'decision has been saved' in decided.json()['detail']
    assert h.client.post(f"{url}/{screened}/archive", headers=head).status_code == 200
    assert [item['application_id'] for item in h.client.get(url).json()['items']] == [keep]
    assert [item['application_id'] for item in h.client.get(f"/staff/vacancies/{vacancy['id']}/applications").json()['items']] == [keep]
    # Other vacancies' applications and unassigned staff cannot be removed through this route.
    assert h.client.post(f"{url}/{h.applications['carol'].id}/archive", headers=head).status_code == 404
    manager = headers(h, 'manager')
    assert h.client.post(f"{url}/{keep}/archive", headers=manager).status_code == 404


@pytest.mark.parametrize("job_status,active,removable", [
    ("failed", False, True),      # the stage stopped (e.g. invalid model output); the run waits for Resume
    ("succeeded", False, True),   # the run missed its next step; staff see Resume, nothing is running
    ("running", False, False),    # the stage is still working
    ("failed", True, False),      # a retry is already queued
])
def test_a_resume_whose_screening_stopped_can_be_removed(monkeypatch, job_status, active, removable):
    app = SimpleNamespace(id=90, vacancy_id=3, candidate_user_id=None, external_name="Floyd")
    run = SimpleNamespace(id=214, kind="screening", configuration_id=62, application_id=90, document_id=None, state={}, status="processing", stage_job_id=829)
    monkeypatch.setattr(external_screening, "scoped", lambda *args, **kwargs: SimpleNamespace(id=3))
    monkeypatch.setattr(external_screening.documents, "owned", lambda *args, **kwargs: app)
    monkeypatch.setattr(external_screening.store, "latest_document", lambda db, app_id: SimpleNamespace(id=7))
    monkeypatch.setattr(external_screening.store, "run", lambda db, document_id: run)
    monkeypatch.setattr(external_screening.store, "has_decision", lambda db, app_id: False)
    monkeypatch.setattr(external_screening.store, "has_active_job", lambda db, app_id: active)
    monkeypatch.setattr(external_screening.store, "receipts", lambda db, app_id: [])
    monkeypatch.setattr(external_screening.recruitment_pipeline.job_store, "get", lambda db, job_id: SimpleNamespace(status=job_status, task_type="resume.recommend", failure_code=None))
    monkeypatch.setattr(external_screening.recruitment_pipeline.evidence, "superseded", lambda *args: False)
    monkeypatch.setattr(external_screening.recruitment_pipeline._persistence, "document_for_summary", lambda *args: None)
    removed = []
    monkeypatch.setattr(external_screening, "soft_delete", lambda db, row: removed.append(row))
    monkeypatch.setattr(external_screening.audit, "record", lambda *args, **kwargs: None)
    db = SimpleNamespace(commit=lambda: None)
    auth = SimpleNamespace(user=SimpleNamespace(id=5))
    if removable:
        assert external_screening.remove(db, 3, auth, 90) == {"application_id": 90, "removed": True} and removed == [app]
    else:
        with pytest.raises(external_screening.jobs.JobError, match="still running"):
            external_screening.remove(db, 3, auth, 90)


def test_timeline_keeps_only_the_current_round(monkeypatch):
    created = datetime(2026, 12, 21, 7, 0, tzinfo=timezone.utc)
    job = lambda i, stage, status: SimpleNamespace(id=i, task_type=stage, status=status, attempts=1,
        created_at=created, started_at=created, completed_at=created if status == "succeeded" else None)
    jobs = [job(1, "resume.extract", "succeeded"), job(2, "resume.match", "failed"), job(3, "resume.match", "succeeded"),
        job(4, "resume.recommend", "succeeded"), job(5, "resume.validate", "succeeded"), job(6, "resume.match", "running")]
    monkeypatch.setattr(external_screening.store, "stage_jobs", lambda *args: jobs)
    steps = external_screening.timeline(None, 1, SimpleNamespace(created_at=None))
    assert [(s["stage"], s["status"]) for s in steps] == [("resume.extract", "succeeded"), ("resume.match", "running")]


def test_new_resumes_pause_while_a_newer_version_is_a_draft(monkeypatch):
    approved, draft = SimpleNamespace(id=1, version=1, status="approved"), SimpleNamespace(id=2, version=2, status="draft")
    monkeypatch.setattr(service.configurations, "configurations", lambda db, vacancy_id: [draft, approved])
    assert service.versions(None, 46) == (approved, draft)
    with pytest.raises(JobError) as paused:
        service.open_for_new_resumes(None, 46)
    assert paused.value.status == 409 and "Version 2 is still a draft" in paused.value.detail
    monkeypatch.setattr(service.configurations, "configurations", lambda db, vacancy_id: [approved])
    service.open_for_new_resumes(None, 46)


def test_closed_external_intake_blocks_new_resumes_and_allows_existing_screening(harness, monkeypatch):
    h = harness
    vacancy, _, staff = prepare(h)
    base = f"/staff/vacancies/{vacancy['id']}"
    intake = f"{base}/intake"
    screening = f"{base}/external-screening"
    monkeypatch.setattr(documents, "validate", lambda data, name: "pdf")
    monkeypatch.setattr(documents, "extract_text", lambda data, kind: {
        "text": "Synthetic resume", "status": "extracted", "truncated": False,
    })

    def upload_resume(key, content):
        return h.client.post(screening + "/uploads", files={"file": ("resume.pdf", content)},
                             headers={**staff, "Idempotency-Key": key})

    uploaded = upload_resume("original-upload", b"original resume")
    assert uploaded.status_code == 201, uploaded.text
    application_id = uploaded.json()["application_id"]
    assert h.client.put(intake, headers=staff, json={"closed": True}).status_code == 200
    blocked = upload_resume("new-upload", b"new resume")
    assert blocked.status_code == 409 and "Intake is closed" in blocked.json()["detail"]
    replayed = upload_resume("original-upload", b"original resume")
    assert replayed.json()["replayed"] and replayed.json()["application_id"] == application_id
    listing = h.client.get(screening).json()
    assert listing["intake_closed"] is True
    assert [row["application_id"] for row in listing["items"]] == [application_id]

    calls = []
    monkeypatch.setattr(recruitment_pipeline, "enabled", lambda: True)
    monkeypatch.setattr(recruitment_pipeline, "advance", lambda db, run: calls.append(run.id))
    started = h.client.post(screening + "/start", headers=staff, json={"application_ids": [application_id]})
    assert started.status_code == 202, started.text
    assert started.json()["accepted"] == 1 and len(calls) == 1

    assert h.client.put(intake, headers=staff, json={"closed": False}).status_code == 200
    assert h.client.get(screening).json()["intake_closed"] is False
    assert upload_resume("new-upload", b"new resume").status_code == 201


def test_scorecards_are_numbered_by_approval_not_by_version(monkeypatch):
    """v1 approved, v2–v3 never approved, v4 approved, v6 a draft: staff see Scorecard 1 and 2, and approving makes 3."""
    when = datetime(2026, 12, 1, tzinfo=timezone.utc)
    rows = [SimpleNamespace(id=74, version=6, status="draft", approved_at=None), SimpleNamespace(id=72, version=4, status="approved", approved_at=when),
            SimpleNamespace(id=70, version=3, status="draft", approved_at=None), SimpleNamespace(id=67, version=1, status="approved", approved_at=when)]
    apps = [SimpleNamespace(id=n, external_name="A", external_email=None, external_phone=None, level=None, level_source=None, experience_years=None) for n in (1, 2)]
    docs = {1: SimpleNamespace(id=11, configuration_id=67), 2: SimpleNamespace(id=12, configuration_id=72)}
    monkeypatch.setattr(service, "scoped", lambda db, vacancy_id, user_id: SimpleNamespace(intake_closed_at=None))
    monkeypatch.setattr(service.configurations, "configurations", lambda db, vacancy_id: rows)
    monkeypatch.setattr(service.store, "page", lambda db, vacancy_id, limit, offset: apps)
    monkeypatch.setattr(service.store, "latest_document", lambda db, app_id: docs[app_id])
    monkeypatch.setattr(service.store, "run", lambda db, doc_id: None)
    monkeypatch.setattr(service.store, "has_decision", lambda db, app_id: False)
    monkeypatch.setattr(service, "field_years", lambda db, app_id, doc: None)
    monkeypatch.setattr(service, "comparison", lambda db, app_id, doc: None)
    monkeypatch.setattr(service.documents, "view", lambda doc: {})
    listed = service.listing(None, 56, SimpleNamespace(user=SimpleNamespace(id=1)))
    assert [(r["version"], r["scorecard"]) for r in listed["items"]] == [(1, 1), (4, 2)]
    assert (listed["screening_version"], listed["screening_scorecard"], listed["draft_version"], listed["next_scorecard"]) == (4, 2, 6, 3)


def test_table_gets_field_years_from_the_latest_screening(monkeypatch):
    NS = SimpleNamespace
    jobs = {1: [NS(payload={"relevant_years": 1.7, "field_years": 4.4})], 2: [NS(payload={"relevant_years": None, "field_years": None})], 3: []}
    monkeypatch.setattr(service.matching.store, "recent_jobs", lambda db, app_id, doc_id: jobs[app_id])
    doc = NS(id=9)
    assert service.field_years(None, 1, doc) == 4.4
    assert service.field_years(None, 2, doc) is None          # an older screening with one judgment
    assert service.field_years(None, 3, doc) is None and service.field_years(None, 1, None) is None
