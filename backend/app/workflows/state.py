from typing import TypedDict

class RecruitmentState(TypedDict,total=False):
    run_id:int
    status:str
    route:str
    job_id:int|None
    screening_result_id:int|None
    extraction_id:int|None
    recommendation_id:int|None
    error:str|None
