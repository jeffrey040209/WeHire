"""Application-scoped file persistence; caller owns transaction/locks."""
from sqlalchemy import func, select
from app.models import User, Application, Document, DocumentContent, ResumeUploadReceipt, Vacancy, VacancyConfiguration, VacancyAssignment


def application(db,identifier,*,lock=False):
    statement=select(Application).join(Vacancy).where(Application.id==identifier)
    if lock:statement=statement.with_for_update(of=Application).execution_options(populate_existing=True)
    return db.scalar(statement)


def candidate_applications(db,user_id):
    return list(db.scalars(select(Application).join(Vacancy).where(Application.candidate_user_id==user_id).order_by(Application.id)))


def approved_configuration(db,vacancy_id):
    return db.scalar(select(VacancyConfiguration).where(VacancyConfiguration.vacancy_id==vacancy_id,
        VacancyConfiguration.status=="approved").order_by(VacancyConfiguration.version.desc()).limit(1))


def versions(db,application_id):
    return list(db.scalars(select(Document).where(Document.application_id==application_id).order_by(Document.version.desc())))


def document(db,application_id,identifier):
    return db.scalar(select(Document).where(Document.application_id==application_id,Document.id==identifier))


def content(db,document_id):
    return db.scalar(select(DocumentContent.file_bytes).where(DocumentContent.document_id==document_id))


def text(db,document_id):
    return db.scalar(select(DocumentContent.extracted_text).where(DocumentContent.document_id==document_id))


def receipt(db,application_id,key):
    return db.scalar(select(ResumeUploadReceipt).where(ResumeUploadReceipt.application_id==application_id,
        ResumeUploadReceipt.idempotency_key==key).execution_options(include_deleted=True))


def add(db,application_id,config_id,user_id,filename,file_type,media_type,data,text):
    version=(db.scalar(select(func.max(Document.version)).where(Document.application_id==application_id)
        .execution_options(include_deleted=True)) or 0)+1
    record=Document(application_id=application_id,configuration_id=config_id,version=version,
        original_filename=filename,file_type=file_type,media_type=media_type,size_bytes=len(data),
        uploaded_by=user_id,validation_version="resume-v1",security_status="validated_unscanned",
        text_status=text["status"],text_truncated=text["truncated"],extraction_version="source-parser-v1")
    db.add(record);db.flush()
    db.add(DocumentContent(document_id=record.id,file_bytes=data,extracted_text=text["text"]));db.flush()
    return record


def add_receipt(db,app_id,document_id,user_id,key,filename):
    db.add(ResumeUploadReceipt(application_id=app_id,document_id=document_id,uploaded_by=user_id,
        idempotency_key=key,submitted_filename=filename))
    db.flush()


def staff_applications(db,vacancy_id,limit,offset):
    statement=select(Application.id,func.coalesce(User.email, Application.external_email, Application.external_name).label("email"),Application.created_at, Application.candidate_user_id,
        User.first_name,User.last_name,func.coalesce(User.phone, Application.external_phone).label("phone"),Application.external_name).outerjoin(
        User,User.id==Application.candidate_user_id).where(Application.vacancy_id==vacancy_id,
        Application.deleted_at.is_(None),User.deleted_at.is_(None))
    total=db.scalar(select(func.count()).select_from(statement.subquery()))
    rows=db.execute(statement.order_by(Application.id.desc()).limit(limit).offset(offset)).all()
    return rows,total


def scoped_application(db, app_id, user_id, *, staff=False):
    statement=select(Application).join(Vacancy).where(Application.id==app_id)
    if staff:statement=statement.where(Application.vacancy_id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id==user_id)))
    else:statement=statement.where(Application.candidate_user_id==user_id)
    return db.scalar(statement)

def vacancy_for_application(db, application):
    return db.scalar(select(Vacancy).where(Vacancy.id==application.vacancy_id))

def lock_application_vacancy(db, application):
    return db.scalar(select(Vacancy).where(Vacancy.id==application.vacancy_id).with_for_update().execution_options(populate_existing=True))

def assigned_vacancy(db, vacancy_id, user_id):
    return db.scalar(select(Vacancy).join(VacancyAssignment).where(
            Vacancy.id==vacancy_id,VacancyAssignment.user_id==user_id,
            Vacancy.deleted_at.is_(None),VacancyAssignment.deleted_at.is_(None)))

def original_configuration(db, originals):
    return db.get(VacancyConfiguration,originals[-1].configuration_id)


def label_external(application, **values):
    for field, value in values.items():
        setattr(application, field, value)
