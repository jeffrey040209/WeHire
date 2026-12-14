"""Real artifact persistence/worker accounting with synthetic image/model inputs."""
import json
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_evidence_postgresql import prepare
from test_assessments import picture,extracted,explanation
from app.agents.model_client import AlibabaProvider
from app.services import assessments,documents,recruitment_pipeline,jobs
from app.services.assessment_images import validate
from app.models import ProcessingJob,LLMCall,RecruitmentRun,ScreeningResult,ScreeningRecommendation
from app.models.assessment import AssessmentSubmission,AssessmentImage,AssessmentImageContent,AssessmentExtraction,AssessmentInterpretation
from app.workers.process_jobs import Worker


def setup(q,monkeypatch):
    case=prepare(q,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:q.settings)
    monkeypatch.setattr(recruitment_pipeline,'enabled',lambda:False)
    return case


def test_upload_images_interpret_and_preserve_screening_separation(queue,monkeypatch):
    q=queue;case=setup(q,monkeypatch)
    responses=iter([extracted(),explanation()])
    def generate(self,snap,messages,ctx):
        ctx.record_response({'usage':{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30},'model':snap.model})
        return json.dumps(next(responses))
    monkeypatch.setattr(AlibabaProvider,'generate',generate)
    images=[validate(picture(),'result.png')]
    with q.sessions() as db:
        result=assessments.upload(db,case.app,case.candidate,'iq','mensa',images,'assessment-upload-001')
        assert assessments.upload(db,case.app,case.candidate,'iq','mensa',images,'assessment-upload-001')['replayed']
        assert db.scalar(select(func.count()).select_from(AssessmentSubmission))==1
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==1
        assert db.scalar(select(func.count()).select_from(AssessmentImageContent))==1
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=db.scalar(select(ProcessingJob));assert job.status=='succeeded',job.failure_code
        assert db.scalar(select(func.count()).select_from(AssessmentExtraction))==1
        assert db.scalar(select(func.count()).select_from(AssessmentInterpretation))==1
        calls=list(db.scalars(select(LLMCall)));assert len(calls)==2
        assert {call.agent_name for call in calls}=={'assessment_ocr','iq_interpretation'}
        assert sum(call.total_tokens for call in calls)==60
        run=db.scalar(select(RecruitmentRun));assert run.kind=='assessment' and run.status=='ready'
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==0
        assert db.scalar(select(func.count()).select_from(ScreeningRecommendation))==0
        listing=assessments.listing(db,case.app,case.candidate)
        assert listing['completion']['processing']['iq']=='succeeded'
        candidate=listing['items'][0]
        assert 'explanation' not in candidate and 'extracted' not in candidate
        staff=assessments.listing(db,case.app,q.user_id,staff=True)['items'][0]
        assert staff['explanation']['highlights']==['D','unverified']
        image=staff['images'][0]
        assert assessments.download(db,case.app,staff['id'],image['id'],case.candidate)[0]==picture()


def test_limits_cross_candidate_idempotency_and_versions(queue,monkeypatch):
    q=queue;case=setup(q,monkeypatch);images=[validate(picture(),'result.png')]
    with q.sessions() as db:
        with pytest.raises(documents.DocumentError):assessments.upload(db,case.app,case.candidate,'iq','mensa',images*4,'too-many-001')
        db.rollback()
        with pytest.raises(documents.DocumentError):assessments.upload(db,case.app,q.user_id,'iq','mensa',images,'wrong-owner-001')
        db.rollback()
        first=assessments.upload(db,case.app,case.candidate,'iq','mensa',images*3,'three-images-001')
        with pytest.raises(documents.DocumentError):assessments.upload(db,case.app,case.candidate,'iq','mensa',images,'three-images-001')
        db.rollback()
        with pytest.raises(documents.DocumentError) as error:
            assessments.upload(db,case.app,case.candidate,'iq','mensa',images,'replace-images-001')
        assert error.value.status==409
        db.rollback()
        assert [row.version for row in assessments.store.submissions(db,case.app,'iq')]==[1]
        assert db.scalar(select(func.count()).select_from(AssessmentImage))==3
