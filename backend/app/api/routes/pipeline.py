"""Assigned staff workflow status and explicit recovery; no raw checkpoint exposure."""
from sqlalchemy.orm import Session
from app.crud import pipeline as _persistence
from fastapi import APIRouter,Depends,HTTPException
from app.core.permissions import require_staff
from app.core.security import require_csrf,AuthContext
from app.db.session import get_db_session
from app.crud import pipeline as store,jobs as job_store
from app.services import recruitment_pipeline as pipeline,vacancies,jobs,vacancy_context
from app.schemas.pipeline import PreparationRequest
router=APIRouter(prefix='/staff/vacancies/{vacancy_id}/pipeline-runs',tags=['Recruitment pipeline'])

def scoped(db,auth,vacancy_id):
    try:return vacancies.scoped(db,vacancy_id,auth.user.id,lock=True)
    except vacancies.VacancyError as error:raise HTTPException(error.status,error.detail) from None

@router.get('')
def history(vacancy_id:int,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    scoped(db,auth,vacancy_id)
    return {'enabled':pipeline.enabled(),'items':[pipeline.summary(db,r) for r in store.for_vacancy(db,vacancy_id)]}

@router.post('/configurations/{configuration_id}/start', status_code=202)
def start(vacancy_id:int, configuration_id:int, payload:PreparationRequest,
          auth:AuthContext=Depends(require_csrf), db:Session=Depends(get_db_session)):
    require_staff(auth)
    try:
        result=pipeline.start(db,auth,vacancy_id,configuration_id,payload)
        db.commit()
        return result
    except (jobs.JobError,vacancies.VacancyError,vacancy_context.ContextError) as error:
        raise HTTPException(error.status,error.detail) from None

@router.post('/{run_id}/resume')
def resume(vacancy_id:int,run_id:int,auth:AuthContext=Depends(require_csrf),db:Session=Depends(get_db_session)):
    require_staff(auth);scoped(db,auth,vacancy_id)
    if not pipeline.enabled():raise HTTPException(409,'Recruitment automation is disabled')
    run=_persistence.lock_scoped_run(db, run_id, vacancy_id)
    if run is None:raise HTTPException(404,'Run not found')
    stage=job_store.get(db,run.stage_job_id) if run.stage_job_id else None
    if stage and stage.status=='failed' and run.kind=='auxiliary':
        raise HTTPException(409,'Use the existing task revision/generation controls to retry this manual task')
    if stage and stage.status=='failed' and pipeline.adopt_completed(db,run,stage):
        stage=None  # A later manual job already redid this stage; continue from its result.
    if stage and stage.status=='failed':
        # Fresh explicit attempt identity, no rewriting old terminal jobs or outputs.
        stage_name={'vacancy':'vacancy_draft','salary':'salary','interview':'interview','questionnaire':'questions'}.get(stage.task_type.split('.')[0])
        if stage_name:
            _persistence.assign_value(run, ('state',), {**run.state,f'{stage_name}_job_id':None})
        _persistence.assign_value(run, ('stage_job_id',), None);_persistence.assign_value(run, ('state',), {**run.state,'generation':run.state.get('generation',0)+1})
    _persistence.assign_value(run, ('actor_id',), auth.user.id)
    try:pipeline.advance(db,run)
    except jobs.JobError as error:raise HTTPException(error.status,error.detail) from None
    db.commit();return pipeline.summary(db,run)
