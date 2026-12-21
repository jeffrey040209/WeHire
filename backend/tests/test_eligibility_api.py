"""Candidate-owned full snapshots, HR review and immutable configuration context."""
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select, func, text
from test_auth import harness,ORIGIN
from test_vacancies import created,seed_scorecard,scorecard,approve,headers
from app.models import Application,ApplicationScreeningContext,EligibilitySubmission,CandidateMandatoryAnswer,AuditEvent,QuestionnaireItem
from app.crud import jobs as job_store, candidate_vacancies as listing
from app.schemas.questionnaire import GenerationRequest,QuestionnaireSnapshot
from app.services import questionnaires, eligibility, application_completion, documents, audit
from test_documents import upload, pdf
from app.api.routes import documents as document_routes
from app.db.soft_delete import soft_delete
from app.schemas.eligibility import SubmitAnswers
from sqlalchemy.exc import IntegrityError


def candidate_headers(h,who="bob"):
    assert h.login(who).status_code==200
    return {"Origin":ORIGIN,"X-CSRF-Token":h.client.get("/auth/csrf").json()["csrf_token"]}


def setup(h,monkeypatch,*,publish=True,rules=True):
    vacancy,version,head=created(h)
    payload=scorecard();payload["mandatory_rules"]=[
        {"name":"Arrangement","requirement":"Accept full-time AND onsite work."},
        {"name":"Alternatives","requirement":"Hold certification A OR B."},
        {"name":"Unclear","requirement":"Unclear nested conditions."}] if rules else []
    saved=seed_scorecard(h.db,vacancy["id"],version["id"],h.users["hr"].id,payload)
    version=saved["versions"][0];assert approve(h,vacancy,version,head).status_code==200
    qid=None
    if rules:
        h.settings.llm_api_key=SecretStr("synthetic-only");monkeypatch.setattr(questionnaires,"get_settings",lambda:h.settings)
        auth=SimpleNamespace(user=h.users["hr"],roles=frozenset({"hr"}))
        jid=questionnaires.enqueue(h.db,auth,vacancy["id"],version["id"],GenerationRequest(),"eligibility-fixture")["id"]
        job=job_store.get(h.db,jid);snap=QuestionnaireSnapshot.model_validate(job.payload)
        qs=[]
        for rule,policy in zip(snap.rules[:2],["all","any"]):
            qs.extend({"rule_id":rule.rule_id,"question":f"Can you confirm condition {n} for {rule.name}?","combination":policy} for n in [1,2])
        result={"configuration_id":version["id"],"source_revision":snap.source_revision,"draft":{"questions":qs,"review_flags":[{"rule_id":snap.rules[2].rule_id,"reason":"Nested condition needs HR review"}]},"provider":snap.provider,"model":snap.model,"model_calls":1}
        qid=questionnaires.finish(h.db,job,result)["questionnaire_id"];h.db.commit()
        if publish:
            response=h.client.post(f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}/questionnaires/{qid}/publish",headers=head,json={"review_confirmed":True});assert response.status_code==200,response.text
    head=candidate_headers(h)
    if rules and not publish:
        # Candidates cannot see or apply until the mandatory questions are published.
        assert vacancy["id"] not in [item["id"] for item in h.client.get("/candidate/vacancies").json()["items"]]
        assert h.client.get(f"/candidate/vacancies/{vacancy['id']}").status_code==404
        assert h.client.post(f"/candidate/vacancies/{vacancy['id']}/apply",headers=head,json={}).status_code==404
    with pytest.MonkeyPatch.context() as legacy:
        if rules and not publish:
            # Applications saved before that gate existed still have to resolve safely.
            legacy.setattr(listing,"open_for_applications",listing.approved)
        response=h.client.post(f"/candidate/vacancies/{vacancy['id']}/apply",headers=head,json={});assert response.status_code==201,response.text
    appid=response.json()["application_id"]
    return appid,version["id"],qid,head,vacancy


def body(h,app_id,answers=None):
    view=h.client.get(f"/applications/{app_id}/mandatory-questions").json()
    return {"configuration_id":view["configuration_id"],"questionnaire_id":view["questionnaire_id"],"previous_submission_id":view["previous_submission_id"],"answers":answers if answers is not None else [{"question_id":q["question_id"],"answer":"yes"} for q in view["questions"]]}


def send(h,app_id,head,payload,key="answer-request-001"):
    return h.client.post(f"/applications/{app_id}/mandatory-answers",headers={**head,"Idempotency-Key":key},json=payload)


def test_candidate_completion_waits_for_saved_mandatory_answers(harness, monkeypatch):
    app_id, _, _, head, _ = setup(harness, monkeypatch)
    # Both assessments may already count from another vacancy when the resume arrives.
    monkeypatch.setattr(application_completion, "status", lambda db, identifier: {
        "complete": True, "received": {"resume": True, "disc": True, "iq": True},
        "missing": [], "processing": {"disc": "succeeded", "iq": "succeeded"},
    })
    path = f"/applications/{app_id}/assessments"
    before = harness.client.get(path).json()["completion"]
    assert before["mandatory_questions"] == "required"
    assert before["submissions_complete"] is False

    payload = body(harness, app_id)
    payload["answers"][0]["answer"] = "need_to_discuss"
    result = send(harness, app_id, head, payload)
    assert result.status_code == 200, result.text

    after = harness.client.get(path).json()["completion"]
    assert after["mandatory_questions"] == "submitted"
    assert after["submissions_complete"] is True


def test_candidate_answers_staff_review_updates_history_and_replay(harness,monkeypatch):
    h=harness;app,cfg,qid,head,vacancy=setup(h,monkeypatch)
    view=h.client.get(f"/applications/{app}/mandatory-questions");assert view.status_code==200
    assert view.json()["can_answer"] and len(view.json()["questions"])==4
    assert "review_reason" not in view.text and "evaluation" not in view.text
    initial=body(h,app);initial["answers"][0]={**initial["answers"][0],"note":"I can start on 15 April."}
    saved=send(h,app,head,initial);assert saved.status_code==200,saved.text
    assert saved.json()["previous_submission_id"]==saved.json()["submission_id"]
    # The note comes back to the candidate beside its answer.
    assert [a["note"] for a in saved.json()["answers"]].count("I can start on 15 April.")==1
    replay=send(h,app,head,initial);assert replay.status_code==200 and replay.json()["replayed"]
    changed={**initial,"answers":[]};assert send(h,app,head,changed).status_code==409
    assert not saved.json()["can_answer"]
    next_body=body(h,app);next_body["answers"]=[{**item,"answer":"need_to_discuss"} for item in next_body["answers"]]
    updated=send(h,app,head,next_body,"answer-request-002");assert updated.status_code==409,updated.text
    assert send(h,app,head,initial,"answer-stale-001").status_code==409
    history=h.client.get(f"/applications/{app}/mandatory-answers/history").json()["items"]
    assert len(history)==1 and len(history[0]["answers"])==4
    headers(h)
    review=h.client.get(f"/staff/applications/{app}/eligibility");assert review.status_code==200,review.text
    assert review.json()["current"]["counts"]=={"met":2,"not_met":0,"unknown":1}
    # Staff see the note in the current evaluation and in history; it does not change the counts above.
    notes=[q["note"] for r in review.json()["current"]["rules"] for q in r["questions"] if q["note"]]
    assert notes==["I can start on 15 April."]
    assert [a["note"] for a in review.json()["history"]["items"][0]["answers"] if a["note"]]==["I can start on 15 April."]
    assert h.db.scalar(select(func.count()).select_from(EligibilitySubmission))==1
    assert h.db.scalar(select(func.count()).select_from(CandidateMandatoryAnswer))==4
    record=h.db.scalar(select(CandidateMandatoryAnswer));record.answer="no"
    with pytest.raises(ValueError,match="immutable"):h.db.flush()
    h.db.rollback()


def test_all_any_mappings_are_application_scoped(harness,monkeypatch):
    h=harness;app,cfg,qid,head,v=setup(h,monkeypatch)
    payload=body(h,app);payload["answers"][0]["answer"]="no";payload["answers"][2]["answer"]="need_to_discuss";payload["answers"][3]["answer"]="no"
    saved=send(h,app,head,payload);assert saved.status_code==200,saved.text
    headers(h);review=h.client.get(f"/staff/applications/{app}/eligibility").json()
    assert [rule["state"] for rule in review["current"]["rules"]]==["not_met","unknown","unknown"]
    assert review["current"]["rules"][2]["reason"]=="manual_review_required"
    assert "not independently verified" in review["current"]["notice"]
    candidate_headers(h,"carol")
    for path in [f"/applications/{app}/mandatory-questions",f"/applications/{app}/mandatory-answers/history"]:assert h.client.get(path).status_code==404
    assert send(h,app,candidate_headers(h,"carol"),payload).status_code==404
    headers(h,"manager");assert h.client.get(f"/staff/applications/{app}/eligibility").status_code==404


def test_invalid_fields_unpublished_flags_csrf_and_configuration(harness,monkeypatch):
    h=harness;app,cfg,qid,head,v=setup(h,monkeypatch)
    payload=body(h,app)
    assert send(h,app,{"Origin":ORIGIN},payload).status_code==403
    assert send(h,app,head,{**payload,"candidate_id":h.users["carol"].id}).status_code==422
    assert send(h,app,head,{**payload,"configuration_id":cfg+99}).status_code==409
    assert send(h,app,head,{**payload,"questionnaire_id":qid+99}).status_code==409
    flag=h.db.scalar(select(QuestionnaireItem).where(QuestionnaireItem.questionnaire_id==qid,QuestionnaireItem.kind=="review_flag"))
    assert send(h,app,head,{**payload,"answers":[{"question_id":flag.id,"answer":"yes"}]}).status_code==422
    assert send(h,app,head,{**payload,"answers":[{"question_id":999999,"answer":"yes"}]}).status_code==422
    assert h.db.scalar(select(func.count()).select_from(EligibilitySubmission))==0


def test_unpublished_and_no_rules_are_unresolved_not_recommendations(harness,monkeypatch):
    h=harness;app,cfg,qid,head,v=setup(h,monkeypatch,publish=False)
    view=h.client.get(f"/applications/{app}/mandatory-questions").json()
    assert not view["can_answer"] and view["questions"]==[]
    assert h.client.get(f"/applications/{app}/assessments").json()["completion"]["mandatory_questions"] == "awaiting_publication"
    assert send(h,app,head,{"configuration_id":cfg,"questionnaire_id":qid,"answers":[]}).status_code==409
    headers(h);review=h.client.get(f"/staff/applications/{app}/eligibility").json();assert review["current"]["counts"]["unknown"]==3
    app2,_,_,_,_=setup(h,monkeypatch,rules=False)
    assert h.client.get(f"/applications/{app2}/assessments").json()["completion"]["mandatory_questions"] == "not_required"
    headers(h);current=h.client.get(f"/staff/applications/{app2}/eligibility").json()["current"]
    assert current["state"]=="no_mandatory_checks" and current["rules"]==[] and "No automatic" in current["notice"]


def test_configuration_binding_survives_new_approval_and_resume_upload(harness,monkeypatch):
    h=harness;app,cfg,qid,head,v=setup(h,monkeypatch)
    payload=body(h,app);assert send(h,app,head,payload).status_code==200
    hr=headers(h)
    clone=h.client.post(f"/staff/vacancies/{v['id']}/drafts",headers=hr,json={"source_version_id":cfg}).json()
    new=clone["versions"][0];assert approve(h,v,new,hr).status_code==200
    head=candidate_headers(h)
    current=h.client.get(f"/applications/{app}/mandatory-questions").json()
    assert current["configuration_id"]==cfg and current["questionnaire_id"]==qid and current["requirements_changed"]
    assert send(h,app,head,{**body(h,app),"configuration_id":new["id"]},"no-switch-answers").status_code==409
    assert h.client.post(f"/applications/{app}/mandatory-context",headers=head,json={"configuration_id":new["id"],"confirmed":True}).status_code==409
    monkeypatch.setattr(documents,"get_settings",lambda:h.settings);monkeypatch.setattr(document_routes,"get_settings",lambda:h.settings)
    uploaded=upload(h,f"/applications/{app}/resumes",{**head,"Idempotency-Key":"pinned-upload-001"},pdf())
    assert uploaded.status_code==201,uploaded.text
    assert uploaded.json()["document"]["configuration_id"]==cfg
    # Original answers remain final; the new configuration is not substituted.
    assert send(h,app,head,body(h,app),"pinned-answer-update").status_code==409
    headers(h);review=h.client.get(f"/staff/applications/{app}/eligibility").json()
    assert review["configuration_id"]==cfg and review["requirements_changed"] and review["current"]["counts"]["met"]==2


def test_legacy_application_requires_explicit_confirmation(harness,monkeypatch):
    h=harness;app,cfg,qid,head,v=setup(h,monkeypatch)
    # A separate retained application created before configuration binding existed.
    legacy=Application(candidate_user_id=h.users["carol"].id,vacancy_id=v["id"]);h.db.add(legacy);h.db.commit()
    head=candidate_headers(h,"carol");path=f"/applications/{legacy.id}"
    current=h.client.get(path+"/mandatory-questions").json()
    assert current["requires_configuration_confirmation"] and not current["questions"]
    assert h.db.scalar(select(ApplicationScreeningContext).where(ApplicationScreeningContext.application_id==legacy.id)) is None
    assert send(h,legacy.id,head,{"configuration_id":cfg,"questionnaire_id":qid,"answers":[]}).status_code==409
    first=h.client.post(path+"/mandatory-context",headers=head,json={"configuration_id":cfg,"confirmed":True})
    assert first.status_code==200 and first.json()["can_answer"]
    assert h.client.post(path+"/mandatory-context",headers=head,json={"configuration_id":cfg,"confirmed":True}).status_code==200
    assert h.db.scalar(select(func.count()).select_from(ApplicationScreeningContext).where(ApplicationScreeningContext.application_id==legacy.id))==1


def test_save_rollback_is_atomic_and_archival_preserves_history(harness,monkeypatch):
    h=harness;app,cfg,qid,head,v=setup(h,monkeypatch)
    payload=body(h,app)
    original=audit.record
    def fail(db,action,**kwargs):
        if action=="eligibility.evaluated":raise RuntimeError("synthetic transaction interruption")
        return original(db,action,**kwargs)
    monkeypatch.setattr(audit,"record",fail)
    auth_user=h.users["bob"].id
    with pytest.raises(RuntimeError,match="synthetic"):
        eligibility.submit(h.db,app,auth_user,SubmitAnswers.model_validate(payload),"atomic-answers-001")
    h.db.rollback()
    assert h.db.scalar(select(func.count()).select_from(EligibilitySubmission))==0
    assert h.db.scalar(select(func.count()).select_from(CandidateMandatoryAnswer))==0
    monkeypatch.setattr(audit,"record",original)
    assert send(h,app,head,payload,"atomic-answers-001").status_code==200
    hr=headers(h)
    assert h.client.post(f"/staff/vacancies/{v['id']}/archive",headers=hr).status_code==200
    head=candidate_headers(h)
    assert not h.client.get(f"/applications/{app}/mandatory-questions").json()["can_answer"]
    assert len(h.client.get(f"/applications/{app}/mandatory-answers/history").json()["items"])==1
    assert send(h,app,head,body(h,app),"archived-answers-001").status_code==409
    soft_delete(h.db,h.db.get(Application,app));h.db.commit()
    assert h.client.get(f"/applications/{app}/mandatory-questions").status_code==404


def test_postgresql_guards_preserve_complete_answer_snapshots(harness,monkeypatch):
    h=harness
    if h.db.bind.dialect.name!="postgresql":pytest.skip("PostgreSQL history trigger checks")
    app,cfg,qid,head,v=setup(h,monkeypatch)
    payload=body(h,app);saved=send(h,app,head,payload);assert saved.status_code==200
    sid=saved.json()["submission_id"]
    for statement in ["UPDATE eligibility_submissions SET evaluation='{}' WHERE application_id=:a",
        "UPDATE candidate_mandatory_answers SET answer='no' WHERE submission_id=:s",
        "UPDATE application_screening_contexts SET basis='first_resume' WHERE application_id=:a",
        "DELETE FROM eligibility_submissions WHERE application_id=:a"]:
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():h.db.execute(text(statement),{"a":app,"s":sid})
    # An incomplete new snapshot cannot commit; all expected answer rows are required.
    with pytest.raises(IntegrityError):
        with h.db.begin_nested():
            h.db.execute(text("""INSERT INTO eligibility_submissions(application_id,configuration_id,questionnaire_id,previous_submission_id,sequence,submitted_by,idempotency_key,request_data,evaluation)
                SELECT application_id,configuration_id,questionnaire_id,id,sequence+1,submitted_by,'incomplete-answer-snapshot',request_data,evaluation FROM eligibility_submissions WHERE id=:s"""),{"s":sid})
            h.db.execute(text("SET CONSTRAINTS check_answer_snapshot IMMEDIATE"))
