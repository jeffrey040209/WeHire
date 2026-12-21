"""Scoped candidate answers and deterministic review; no model calls or screening reruns."""
from sqlalchemy.exc import IntegrityError
from app.crud import eligibility as _persistence
from app.agents.eligibility import evaluate
from app.core.datetime_display import display_datetime
from app.crud import eligibility as store,documents as documents_store,questionnaires as questionnaire_store,candidate_vacancies
from app.services import audit,documents,application_context,questionnaires,application_policy


class EligibilityError(Exception):
    def __init__(self,status,detail):self.status,self.detail=status,detail


def scoped(db,application_id,user_id,*,staff=False,lock=False):
    application=documents.owned(db,application_id,user_id,staff=staff)
    if lock:
        _persistence.lock_application_vacancy(db, application)
        application=documents_store.application(db,application_id,lock=True)
        application=documents.owned(db,application_id,user_id,staff=staff)
    return application


def data(db,application):
    vacancy=_persistence.vacancy_for_application(db, application)
    binding=store.binding(db,application.id)
    latest_config=candidate_vacancies.approved(db,application.vacancy_id)
    files=documents_store.versions(db,application.id)
    # Legacy imports without a binding must confirm the earliest original's context.
    config=(store.configuration(db,binding.configuration_id) if binding else
        store.configuration(db,files[-1].configuration_id) if files else latest_config)
    valid=bool(config and config.deleted_at is None and config.vacancy_id==application.vacancy_id and config.status=="approved")
    available=bool(valid and vacancy and vacancy.status=="approved")
    publication=questionnaire_store.published(db,config.id) if valid else None
    items=questionnaire_store.items(db,publication.id) if publication else []
    required=questionnaires.rules(db,config.id) if valid else []
    latest=store.latest(db,application.id)
    same=bool(binding and binding.deleted_at is None and valid and
        (latest is None or (publication and latest.configuration_id==config.id and latest.questionnaire_id==publication.id)))
    file_mismatch=bool(binding and files and files[0].configuration_id!=binding.configuration_id)
    rows=store.answers(db,latest.id) if latest and same else []
    values={row.question_id:row.answer for row in rows}
    notes={row.question_id:row.note for row in rows if row.note}
    return dict(application=application,binding=binding,config=config,publication=publication,items=items,rules=required,
        latest=latest,answers=values,notes=notes,answers_open=application_policy.can_submit(db,application,"answers"),available=available,consistent=same and not file_mismatch,
        file_mismatch=file_mismatch,requirements_changed=bool(binding and latest_config and latest_config.id!=binding.configuration_id))


def evaluation(info):
    if info["application"].candidate_user_id is None and info["application"].external_name and info["config"] and not info["rules"]:
        return {"state":"no_mandatory_checks", "counts":{"met":0,"not_met":0,"unknown":0}, "rules":[], "basis":"external_screening", "notice":"External resume screening; mandatory eligibility checks do not apply."}
    result=evaluate([rule.model_dump() for rule in info["rules"]],
        [{key:getattr(item,key) for key in ("id","rule_id","kind","question","position","combination")} for item in info["items"]],
        info["answers"],available=info["available"],published=info["publication"] is not None,consistent=info["consistent"],
        notes=info.get("notes"))
    if not info["binding"] or not info["config"]:
        result["state"]="unknown";result["context_reason"]="unconfirmed_configuration"
    elif info["file_mismatch"]:result["context_reason"]="resume_configuration_mismatch"
    elif info["requirements_changed"]:result["context_reason"]="newer_requirements_available_application_remains_pinned"
    return result


def candidate_view(info):
    config=info["config"];publication=info["publication"];latest=info["latest"]
    can_answer=bool(latest is None and info["binding"] and info["available"] and publication and info["consistent"] and
        any(item.kind=="question" for item in info["items"]))
    questions=[{"question_id":item.id,"rule_id":item.rule_id,"question":item.question,
        "position":item.position,"combination":item.combination} for item in info["items"] if item.kind=="question"] if info["binding"] and publication else []
    return {"application_id":info["application"].id,"configuration_id":config.id if config else None,
        "questionnaire_id":publication.id if publication else None,"previous_submission_id":latest.id if latest else None,
        "role_title":config.title if config else None,"role_context":{field:getattr(config,field) for field in ("location","employment_type","jd")} if config else None,"requires_configuration_confirmation":info["binding"] is None,
        "can_confirm_configuration":info["binding"] is None and info["available"],
        "requirements_changed":info["requirements_changed"],"can_answer":can_answer and info.get("answers_open", True),
        "no_mandatory_rules":bool(info["binding"] and config and not info["rules"]),
        "blocked_rule_count":len({item.rule_id for item in info["items"] if item.kind=="review_flag"}),
        "questions":questions,"answers":[{"question_id":key,"answer":value,"note":info["notes"].get(key)} for key,value in sorted(info["answers"].items())],
        "notice":"Your answers are candidate-reported confirmations. Every question needs an answer before you can save. Submitted answers are final and cannot be edited. Need to discuss responses remain unresolved for manual HR review.",
        "timezone":"Asia/Kuala_Lumpur"}


def candidate(db,application_id,user_id):
    return candidate_view(data(db,scoped(db,application_id,user_id)))


def mandatory_question_status(db, application):
    """Candidate submission progress is independent of the eligibility outcome."""
    info = data(db, application)
    if info["binding"] is None:
        return "confirmation_required" if info["available"] else "unavailable"
    if not info["available"] or not info["consistent"]:
        return "unavailable"
    if not info["rules"]:
        return "not_required"
    if info["publication"] is None:
        return "awaiting_publication"
    question_ids = {item.id for item in info["items"] if item.kind == "question"}
    if not question_ids:
        return "not_required"
    return "submitted" if question_ids.issubset(info["answers"]) else "required"


def confirm(db,application_id,user_id,payload):
    app=scoped(db,application_id,user_id,lock=True);info=data(db,app)
    if payload.confirmed is not True:raise EligibilityError(422,"Confirm the application requirements explicitly")
    existing=info["binding"]
    if existing:
        if existing.deleted_at is not None or existing.configuration_id!=payload.configuration_id:
            raise EligibilityError(409,"This application's requirements cannot be changed automatically")
        db.commit();return candidate_view(data(db,app))
    if not info["available"] or info["config"].id!=payload.configuration_id:
        raise EligibilityError(409,"Requirements changed or are unavailable; refresh before confirming")
    application_context.pin(db,app,info["config"],user_id,"candidate_confirmation")
    db.commit();return candidate_view(data(db,app))


def canonical(payload):
    result=payload.model_dump(mode="json")
    result["answers"]=sorted(result["answers"],key=lambda item:item["question_id"])
    return result


def submit(db,application_id,user_id,payload,key):
    app=scoped(db,application_id,user_id,lock=True)
    request=canonical(payload);receipt=store.receipt(db,application_id,key)
    if receipt:
        if receipt.deleted_at is not None or receipt.submitted_by!=user_id or receipt.request_data!=request:
            raise EligibilityError(409,"Answer request key is reserved for a different submission")
        audit.record(db,"eligibility.answers_replayed",actor_id=user_id,vacancy_id=app.vacancy_id,
            application_id=app.id,configuration_id=receipt.configuration_id)
        db.commit();return {**candidate_view(data(db,app)),"submission_id":receipt.id,"replayed":True}
    if not application_policy.can_submit(db,app,"answers"):
        raise EligibilityError(409,"Submitted mandatory answers are final. You may apply again after six months.")
    info=data(db,app);publication=info["publication"];config=info["config"]
    if not info["binding"]:raise EligibilityError(409,"Confirm your application's requirements before answering")
    if not (info["available"] and info["consistent"] and publication and config and
        config.id==payload.configuration_id and publication.id==payload.questionnaire_id):
        raise EligibilityError(409,"Published questions do not match this application's requirements; refresh or contact recruitment")
    latest=info["latest"]
    if (latest.id if latest else None)!=payload.previous_submission_id:
        raise EligibilityError(409,"Answers changed in another request. Reload before saving again")
    allowed={item.id for item in info["items"] if item.kind=="question"}
    if not allowed:raise EligibilityError(409,"There are no answerable published questions")
    if any(item.question_id not in allowed for item in payload.answers):
        raise EligibilityError(422,"Only published questions for this application may be answered")
    # Every published question needs an answer; a partial snapshot would leave rules unresolved downstream.
    if {item.question_id for item in payload.answers}!=allowed:
        raise EligibilityError(422,"Answer every mandatory question before saving")
    info["answers"]={item.question_id:item.answer for item in payload.answers}
    info["notes"]={item.question_id:item.note for item in payload.answers if item.note}
    result=evaluation(info)
    record=_persistence.make_submission(application_id=app.id,configuration_id=config.id,questionnaire_id=publication.id,
        previous_submission_id=latest.id if latest else None,sequence=latest.sequence+1 if latest else 1,
        submitted_by=user_id,idempotency_key=key,request_data=request,evaluation=result)
    try:
        _persistence.add_record(db, record);db.flush()
        for item in payload.answers:
            _persistence.add_record(db, _persistence.make_answer(submission_id=record.id,questionnaire_id=publication.id,
                configuration_id=config.id,question_id=item.question_id,answer=item.answer,note=item.note))
        for action in ("eligibility.answers_submitted","eligibility.evaluated"):
            audit.record(db,action,actor_id=user_id,vacancy_id=app.vacancy_id,application_id=app.id,configuration_id=config.id)
        db.commit()
    except IntegrityError:
        db.rollback();raise EligibilityError(409,"Answers changed concurrently; retry the same request key") from None
    return {**candidate_view(data(db,app)),"submission_id":record.id,"replayed":False}


def history_view(db,application_id,*,staff=False):
    items=[]
    for record in store.history(db,application_id):
        row={"id":record.id,"sequence":record.sequence,"previous_submission_id":record.previous_submission_id,
            "configuration_id":record.configuration_id,"questionnaire_id":record.questionnaire_id,
            "created_at":display_datetime(record.created_at),
            "answers":[{"question_id":item.question_id,"answer":item.answer,"note":item.note} for item in store.answers(db,record.id)]}
        if staff:row["evaluation_at_submission"]=record.evaluation
        items.append(row)
    return {"items":items,"limit":50,"timezone":"Asia/Kuala_Lumpur"}


def history(db,application_id,user_id):
    scoped(db,application_id,user_id);return history_view(db,application_id)


def staff(db,application_id,user_id):
    app=scoped(db,application_id,user_id,staff=True);info=data(db,app)
    return {"application_id":app.id,"configuration_id":info["config"].id if info["config"] else None,
        "questionnaire_id":info["publication"].id if info["publication"] else None,
        "submission_id":info["latest"].id if info["latest"] else None,"requirements_changed":info["requirements_changed"],
        "resume_configuration_mismatch":info["file_mismatch"],"current":evaluation(info),
        "history":history_view(db,application_id,staff=True)}
