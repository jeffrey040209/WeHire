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


class ResumeList(BaseModel):
    items:list[DocumentView]
    max_bytes:int
    can_submit:bool
    timezone:str="Asia/Kuala_Lumpur"


class UploadResult(BaseModel):
    document:DocumentView
    created:bool
    replayed:bool
    duplicate:bool
    message:str="Resume received. Screening status is managed by recruitment."


class StaffApplicationView(BaseModel):
    application_id:int
    candidate_email:str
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
