"""Public metadata only. File content is returned only by authorised downloads."""
from pydantic import BaseModel


class DocumentView(BaseModel):
    id:int
    application_id:int
    configuration_id:int
    version:int
    original_filename:str
    file_type:str
    media_type:str
    size_bytes:int
    uploaded_by:int
    security_status:str
    text_status:str
    text_truncated:bool
    extraction_version:str
    created_at:str


class ApplicationCompletion(BaseModel):
    complete:bool
    received:dict[str,bool]
    missing:list[str]
    processing:dict[str,str]


class ResumeList(BaseModel):
    completion:ApplicationCompletion
    items:list[DocumentView]
    max_bytes:int
    can_submit:bool
    timezone:str="Asia/Kuala_Lumpur"


class UploadResult(BaseModel):
    completion:ApplicationCompletion
    document:DocumentView
    created:bool
    replayed:bool
    duplicate:bool
    message:str="Resume received. Complete the required DISC and IQ result uploads for this application. Screening continues separately."


class StaffApplicationView(BaseModel):
    application_id:int
    candidate_email:str
    candidate_name:str|None=None
    candidate_phone:str|None=None
    is_external:bool=False
    created_at:str

class StaffVacancyContext(BaseModel):
    id:int
    title:str
    status:str

class StaffApplicationList(BaseModel):
    vacancy:StaffVacancyContext
    items:list[StaffApplicationView]
    total:int
    limit:int
    offset:int
