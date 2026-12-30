"""Assigned-staff salary research, bounded tool calls and explicit approval/application."""
import json
from datetime import datetime, timezone
from app.services import ai_models
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.core.security import aware, role_names
from app.agents.model_client import configured
from app.crud import salary as store, jobs as job_store, vacancies as vacancy_store
from app.schemas.salary import MarketResult, MarketSnapshot, PublicSource, ResearchSnapshot, ResearchResult
from app.services import vacancies, jobs, audit
from app.services import llm_calls
from app.services.salary_scoring import calculate, validate_evidence
from app.tools.tavily_search import TavilySearch, SearchError, sources
from app.agents import salary_research
from app.services import recruitment_pipeline
from app.services.document_processing import ProcessingError
from app.workers import handlers

TASK="salary.research"
MARKET_TASK="salary.market"

def source(db,user_id,vacancy_id,config_id,*,lock=False):
    vacancy=vacancies.scoped(db,vacancy_id,user_id,lock=lock);vacancies.editable(vacancy)
    config=vacancies.get_version(db,vacancy,config_id)
    if config.status not in {"draft","approved"}: raise jobs.JobError(409,"Use a live draft or approved configuration")
    return vacancy,config

def changed_inputs(config, snapshot):
    """Compare research inputs, not unrelated scorecard/configuration revisions."""
    changed = [key for key, value in snapshot.role.items() if getattr(config, key) != value]
    reference = salary_reference(config, snapshot)
    if any(reference[key] != getattr(snapshot, key) for key in ("internal_min", "internal_max", "comparison_basis")):
        changed.append("salary_reference")
    return changed


def current(config, snapshot):
    return not changed_inputs(config, snapshot)

def view(db,auth,job,config):
    data=jobs.status(db,auth,job.id); snapshot=ResearchSnapshot.model_validate(job.payload)
    row=store.research(db,job.id)
    reviews=store.reviews(db,row.id) if row else []
    expired=(aware(job_store.clock(db))-datetime.fromisoformat(snapshot.as_of).replace(tzinfo=timezone.utc)).days>get_settings().salary_research_fresh_days
    stale_reasons = changed_inputs(config, snapshot) + (["expired"] if expired else [])
    return {**data,"research_id":row.id if row else None,"configuration_revision":config.revision,"inputs":{key:getattr(snapshot,key) for key in
        ("experience_min","experience_max","currency","period","internal_min","internal_max")},
        "stale":bool(stale_reasons),"stale_reasons":stale_reasons,"reviews":[{"action":r.action,"reason":r.reason,
            "actor_id":r.actor_id,"created_at":display_datetime(r.created_at)} for r in reviews],
        "tool_calls":[{"id":r.id,"attempt":r.attempt,"search_number":r.search_number,"status":r.status,
            "error_code":r.error_code,"reported_credits":r.reported_credits,"created_at":display_datetime(r.created_at)} for r in store.calls(db,job.id)]}

def record(db,auth,vid,cid,identifier,*,lock=False):
    vacancy,config=source(db,auth.user.id,vid,cid,lock=lock);job=job_store.get(db,identifier)
    if job is None or job.vacancy_id!=vid or job.task_type!=TASK or job.payload.get('configuration_id')!=cid:
        raise jobs.JobError(404,"Salary research not found")
    return vacancy,config,job

def salary_reference(config, request):
    """Use saved role pay only when both limits and their units match the research."""
    compatible = (config.salary_min is not None and config.salary_max is not None
        and config.salary_currency == request.currency and config.salary_period == request.period)
    return {"internal_min": config.salary_min if compatible else None,
        "internal_max": config.salary_max if compatible else None,
        "comparison_basis": "saved_role_salary" if compatible else None}


def enqueue(db,auth,vid,cid,request,key,*,commit=True):
    _,config=source(db,auth.user.id,vid,cid,lock=True)
    if config.revision!=request.revision: raise jobs.JobError(409,"Role changed; refresh before researching")
    fingerprint=jobs.digest(json.dumps(request.model_dump(mode='json'),sort_keys=True))
    old=job_store.by_key(db,auth.user.id,vid,jobs.digest("salary:"+key))
    if old:
        if old.deleted_at is not None or old.task_type!=TASK or old.vacancy_id!=vid or old.payload.get('configuration_id')!=cid or old.payload_hash!=fingerprint:
            raise jobs.JobError(409,"Request key belongs to another research request")
        return view(db,auth,old,config)
    if commit:
        recruitment_pipeline.guard_manual(db,cid,stage="salary")
    settings=ai_models.applied(db, get_settings())
    if not settings.tavily_api_key or not settings.tavily_api_key.get_secret_value() or not configured(settings):
        raise jobs.JobError(503,"Configure TAVILY_API_KEY and the LLM provider (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL)")
    role={key:getattr(config,key) for key in ('title','seniority','location','employment_type','work_mode','min_experience_years')}
    if not all(role[key] for key in ('title','seniority','location','employment_type')):
        raise jobs.JobError(422,"Staff must save title, seniority, location and employment type first")
    if store.active(db, vid, cid):
        raise jobs.JobError(409,"Salary research is already processing for this configuration")
    today=aware(job_store.clock(db)).date().isoformat()
    queries=search_queries(role,request,today)
    snapshot=ResearchSnapshot(**request.model_dump(),**salary_reference(config,request),configuration_id=cid,source_revision=config.revision,
        role=role,as_of=today,queries=[q[:1000] for q in queries],min_sources=settings.salary_min_sources,
        model=settings.llm_model,base_url=settings.llm_base_url,temperature=settings.llm_temperature,
        timeout_seconds=settings.scorecard_timeout_seconds,max_tokens=settings.llm_max_tokens,
        )
    job,created=job_store.insert_once(db,dict(requested_by_id=auth.user.id,vacancy_id=vid,application_id=None,
        task_type=TASK,payload=snapshot.model_dump(mode='json'),payload_hash=fingerprint,idempotency_hash=jobs.digest('salary:'+key),
        status='queued',attempts=0,max_attempts=settings.job_max_attempts,available_at=job_store.clock(db)))
    if not created: raise jobs.JobError(409,"Concurrent request; retry the original key")
    audit.job_event(db,job,'job.enqueued')
    if commit:
        recruitment_pipeline.on_auxiliary(db,job)
    (db.commit() if commit else db.flush())
    return view(db,auth,job,config)

def search_queries(role,request,today):
    base=" ".join(str(part) for part in (role['title'],role.get('seniority'),f"{request.experience_min}-{request.experience_max} years experience",
        role['location'],role['employment_type'],request.currency) if part)
    return [f"{base} base salary job vacancy {today[:4]}", f"{base} salary survey guide {today[:4]}"]


def enqueue_market(db,auth,role,request,key):
    """Public market research for a role title staff named that is not one of their vacancies.
    Same searches, budget and AI interpretation as vacancy research; the result is informational only."""
    if not role_names(db,auth.user.id).intersection({"hr","hiring_manager"}): raise jobs.JobError(403,"Staff access required")
    fingerprint=jobs.digest(json.dumps({"role":role.model_dump(mode='json'),**request.model_dump(mode='json')},sort_keys=True))
    old=job_store.by_key(db,auth.user.id,None,jobs.digest("salary-market:"+key))
    if old:
        if old.deleted_at is not None or old.task_type!=MARKET_TASK or old.payload_hash!=fingerprint:
            raise jobs.JobError(409,"Request key belongs to another research request")
        return {"id":old.id,"status":old.status}
    settings=ai_models.applied(db, get_settings())
    if not settings.tavily_api_key or not settings.tavily_api_key.get_secret_value() or not configured(settings):
        raise jobs.JobError(503,"Configure TAVILY_API_KEY and the LLM provider (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL)")
    if store.active_market(db,auth.user.id):
        raise jobs.JobError(409,"A market salary search is already running; wait for it to finish")
    today=aware(job_store.clock(db)).date().isoformat()
    values={**role.model_dump(),"min_experience_years":None}
    snapshot=MarketSnapshot(**request.model_dump(),role=values,as_of=today,
        queries=[q[:1000] for q in search_queries(values,request,today)],min_sources=settings.salary_min_sources,
        model=settings.llm_model,base_url=settings.llm_base_url,temperature=settings.llm_temperature,
        timeout_seconds=settings.scorecard_timeout_seconds,max_tokens=settings.llm_max_tokens)
    job,created=job_store.insert_once(db,dict(requested_by_id=auth.user.id,vacancy_id=None,application_id=None,
        task_type=MARKET_TASK,payload=snapshot.model_dump(mode='json'),payload_hash=fingerprint,idempotency_hash=jobs.digest('salary-market:'+key),
        status='queued',attempts=0,max_attempts=settings.job_max_attempts,available_at=job_store.clock(db)))
    if not created: raise jobs.JobError(409,"Concurrent request; retry the original key")
    audit.job_event(db,job,'job.enqueued')
    db.commit()
    return {"id":job.id,"status":job.status}


def snapshot_of(job):
    return (MarketSnapshot if job.task_type==MARKET_TASK else ResearchSnapshot).model_validate(job.payload)


def search_tool(context,query,number):
    settings=get_settings(); lease=context.llm_recorder.lease
    # Short independent transaction reserves local budget before the outbound request.
    with context.data_sessions() as db:
        job,_=jobs.owned(db,lease)
        if job is None:
            raise handlers.LeaseLost()
        snapshot=snapshot_of(job)
        if not 1<=number<=len(snapshot.queries) or query!=snapshot.queries[number-1]:
            raise SearchError('research_request')
        cached=store.cached_search(db,job.id,number,query)
        if cached: return list(cached.data['sources'])
        now=aware(job_store.clock(db)); timestamp=now.isoformat()
        row=store.reserve(db,now.strftime('%Y-%m'),settings.tavily_monthly_search_limit,
            job_id=job.id,attempt=lease.attempt,search_number=number,tool='tavily_basic_search',query=query,status='started')
        if row is None: raise SearchError('research_budget')
        identifier=row.id;db.commit()
    try:
        data=TavilySearch(settings).invoke(query,context)
        clean=sources(data,timestamp)
        usage=data.get('usage') if isinstance(data.get('usage'),dict) else {}
        credits=usage.get('credits')
        with context.data_sessions() as db:
            store.finish_tool(db,identifier,status='completed',data={'sources':clean},
                provider_request_id=llm_calls.safe_identifier(data.get('request_id')),
                reported_credits=credits if type(credits) is int and 0<=credits<=1000 else None)
            db.commit()
        return clean
    except BaseException as error:
        with context.data_sessions() as db:
            store.finish_tool(db,identifier,status='failed' if isinstance(error,SearchError) else 'interrupted',
                error_code=error.code if isinstance(error,SearchError) else 'research_interrupted');db.commit()
        raise

def process(context,snapshot):
    with context.data_sessions() as db:
        job=job_store.get(db,context.llm_recorder.lease.job_id)
        try: _,config=source(db,job.requested_by_id,job.vacancy_id,snapshot.configuration_id)
        except (vacancies.VacancyError,jobs.JobError): raise ProcessingError('draft_inputs_changed') from None
        if not current(config,snapshot): raise ProcessingError('draft_inputs_changed')
    return salary_research.run(context,snapshot)


def process_market(context,snapshot):
    return salary_research.run(context,snapshot)


def finish_market(db,job,raw):
    snapshot=MarketSnapshot.model_validate(job.payload);result=MarketResult.model_validate(raw)
    if result.as_of!=snapshot.as_of: raise ValueError('Research provenance mismatch')
    observed_sources(db,job,result)
    validate_evidence(result.interpretation,result.sources,snapshot)
    result.calculation=calculate(result.interpretation,result.sources,snapshot)
    return result.model_dump(mode='json')


def observed_sources(db,job,result):
    # Ensure every public source was actually observed by this job's tool calls.
    # Compare through the same schema normalisation (e.g. whitespace stripping) the agent applied.
    observed=[PublicSource(source_id='observed',**row).model_dump(exclude={'source_id'})
        for call in store.calls(db,job.id) if call.status=='completed' and call.data for row in call.data['sources']]
    urls=set()
    for number,item in enumerate(result.sources,1):
        if item.source_id!=f'source-{number}' or item.url in urls:
            raise ValueError('Unknown or duplicate salary source')
        urls.add(item.url)
        if item.model_dump(exclude={'source_id'}) not in observed:
            raise ValueError('Salary source changed')


def finish(db,job,raw):
    snapshot=ResearchSnapshot.model_validate(job.payload);result=ResearchResult.model_validate(raw)
    if (result.configuration_id,result.source_revision,result.as_of)!=(snapshot.configuration_id,snapshot.source_revision,snapshot.as_of):
        raise ValueError('Research provenance mismatch')
    observed_sources(db,job,result)
    validate_evidence(result.interpretation,result.sources,snapshot)
    result.calculation=calculate(result.interpretation,result.sources,snapshot)
    config=vacancy_store.configuration(db,job.vacancy_id,snapshot.configuration_id)
    result.stale=config is None or not current(config,snapshot)
    if store.research(db,job.id) is None: store.add_research(db,job_id=job.id,configuration_id=snapshot.configuration_id,data=result.model_dump(mode='json'))
    audit.record(db,'salary.researched',actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,configuration_id=snapshot.configuration_id,job_id=job.id)
    return result.model_dump(mode='json')

def review(db,auth,vid,cid,identifier,request):
    vacancy,config,job=record(db,auth,vid,cid,identifier,lock=True)
    row=store.research(db,job.id)
    if row is None or job.status!='succeeded': raise jobs.JobError(409,'Research is not ready')
    previous_revision = config.revision
    previous=store.reviews(db,row.id)
    if any(r.action==request.action for r in previous): return view(db,auth,job,config)
    if config.revision != request.revision:
        raise jobs.JobError(409, 'Draft updated; refresh the draft before applying salary')
    if view(db,auth,job,config)['stale']:
        raise jobs.JobError(409,'Salary research inputs changed or expired; generate fresh research')
    result=ResearchResult.model_validate(row.data); calculation=result.calculation
    if any(r.action=='dismiss' for r in previous): raise jobs.JobError(409,'Research was dismissed')
    if request.action=='apply':
        if calculation['status']!='proposal': raise jobs.JobError(409,'Insufficient evidence cannot be applied')
        if calculation['internal_band_conflict'] and not request.acknowledge_band_conflict:
            raise jobs.JobError(409,'Explicitly acknowledge the saved salary-reference conflict')
        vacancies.ensure_draft(config,request.revision)
        values={key:getattr(config,key) for key in vacancies.BRIEF_FIELDS}
        values.update(salary_min=calculation['minimum'],salary_max=calculation['maximum'],
            salary_currency=calculation['currency'],salary_period=calculation['period'])
        vacancy_store.save_brief(db,vacancy,config,values,invalidate_scorecard=False)
    store.add_review(db,research_id=row.id,actor_id=auth.user.id,action=request.action,reason=request.reason,
        data={'configuration_revision':config.revision,'acknowledge_band_conflict':request.acknowledge_band_conflict})
    audit.record(db,'salary.'+request.action,actor_id=auth.user.id,vacancy_id=vid,configuration_id=cid,job_id=job.id)
    if request.action in {'apply', 'dismiss'}:
        recruitment_pipeline.on_reviewed_stage(db,job,'salary',auth.user.id, previous_revision=previous_revision)
    db.commit();return view(db,auth,job,config)
