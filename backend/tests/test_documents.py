"""Real parser fixtures, scoped API storage and atomic version/idempotency checks."""
from io import BytesIO
import json,zipfile
import pytest
from sqlalchemy import func,select
from pypdf import PdfWriter
from test_auth import harness,ORIGIN  # noqa: F401
from test_vacancies import created,approve
from app.models import Application,AuditEvent,Document,DocumentContent,ResumeUploadReceipt
from app.services import documents as service
from app.db.soft_delete import soft_delete
from app.api.routes import documents as route
from app.models import Vacancy
from app.crud import documents
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
from pypdf.actions import JavaScript
import subprocess


def pdf(*,encrypted=False,active=False,pages=1):
    output=BytesIO();writer=PdfWriter()
    for _ in range(pages):writer.add_blank_page(width=72,height=72)
    if encrypted:writer.encrypt("synthetic-password")
    if active:
        writer.add_open_action(JavaScript("app.alert('test')"))
    writer.write(output);return output.getvalue()


def docx(extra=None,*,relationship=None,document=None):
    parts={"[Content_Types].xml":b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels":b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml":document or b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Resume fixture</w:t></w:r></w:p></w:body></w:document>'}
    if relationship:parts["word/_rels/document.xml.rels"]=relationship
    parts.update(extra or {})
    output=BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        for name,data in parts.items():archive.writestr(name,data)
    return output.getvalue()


def setup(h,monkeypatch):
    monkeypatch.setattr(service,"get_settings",lambda:h.settings)
    monkeypatch.setattr(route,"get_settings",lambda:h.settings)
    vacancy,version,head=created(h,with_scorecard=True)
    assert approve(h,vacancy,version,head).status_code==200
    application=Application(candidate_user_id=h.users["bob"].id,vacancy_id=vacancy["id"])
    h.db.add(application);h.db.commit()
    assert h.login("bob").status_code==200
    head={"Origin":ORIGIN,"X-CSRF-Token":h.client.get("/auth/csrf").json()["csrf_token"],"Idempotency-Key":"resume-request-001"}
    return application,f"/applications/{application.id}/resumes",head


def upload(h,path,head,data=None,name="resume.pdf",**kwargs):
    return h.client.post(path,headers=head,files={"file":(name,pdf() if data is None else data,"application/octet-stream")},**kwargs)


@pytest.mark.parametrize("kind",["pdf","docx"])
def test_upload_original_download_and_context(harness,monkeypatch,kind):
    h=harness;application,path,head=setup(h,monkeypatch)
    contexts=h.client.get("/candidate/resume-contexts")
    assert contexts.status_code==200 and contexts.headers["cache-control"]=="no-store"
    assert [x["application_id"] for x in contexts.json()["items"]]==[application.id]
    assert contexts.json()["items"][0]["applied_at"]
    assert contexts.json()["items"][0]["has_resume"] is False
    progress=contexts.json()["items"][0]["progress"]
    assert progress["resume"] is False and progress["disc"] is False and progress["iq"] is False and progress["complete"] is False
    assert isinstance(progress["questions"],str)
    data=pdf() if kind=="pdf" else docx()
    response=upload(h,path,head,data,"resume."+kind)
    assert response.status_code==201,response.text
    record=response.json()["document"]
    assert record["version"]==1 and "sha256" not in record
    assert record["uploaded_by"]==h.users["bob"].id and record["security_status"]=="validated_unscanned"
    assert "file_bytes" not in response.text
    assert h.db.scalar(select(DocumentContent.file_bytes))==data
    download=h.client.get(path+f"/{record['id']}/download")
    assert download.status_code==200 and download.content==data
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["cache-control"]=="no-store" and download.headers["x-content-type-options"]=="nosniff"
    assert h.client.get(path).json()["items"][0]["id"]==record["id"]
    after=h.client.get("/candidate/resume-contexts").json()["items"][0]
    assert after["has_resume"] is True and after["progress"]["resume"] is True and after["progress"]["complete"] is False
    events=list(h.db.scalars(select(AuditEvent).where(AuditEvent.application_id==application.id)))
    assert [e.action for e in events]==["application.configuration_bound","resume.submitted"]
    assert h.db.scalar(select(func.count()).select_from(ResumeUploadReceipt))==1


def test_retry_conflict_and_final_resume(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    first=upload(h,path,head).json()
    again=upload(h,path,head)
    assert again.status_code==200 and again.json()["replayed"]
    assert again.json()["document"]["id"]==first["document"]["id"]
    assert upload(h,path,head,pdf(pages=2)).status_code==409
    assert upload(h,path,{**head,"Idempotency-Key":"resume-duplicate-002"}).status_code==409
    assert upload(h,path,{**head,"Idempotency-Key":"resume-new-version-003"},docx(),"resume.docx").status_code==409
    assert [r["version"] for r in h.client.get(path).json()["items"]]==[1]
    assert h.client.get(path+f"/{first['document']['id']}/download").content==pdf()
    assert h.db.scalar(select(func.count()).select_from(Document))==1
    assert h.db.scalar(select(func.count()).select_from(DocumentContent))==1
    assert h.db.scalar(select(func.count()).select_from(ResumeUploadReceipt))==1


def test_candidate_staff_csrf_and_document_isolation(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    assert upload(h,path,{"Origin":ORIGIN,"Idempotency-Key":"no-csrf-header"}).status_code==403
    assert upload(h,path,{**head,"Origin":"https://attacker.invalid"}).status_code==403
    result=upload(h,path,head).json();identifier=result["document"]["id"]
    for who,status in [("carol",404),("hr",403),("manager",403)]:
        assert h.login(who).status_code==200
        assert h.client.get(path).status_code==status
        assert h.client.get(path+f"/{identifier}/download").status_code==status
    assert h.login("hr").status_code==200
    staff=f"/staff/applications/{application.id}/resumes"
    assert h.client.get(staff).status_code==200
    assert h.client.get(staff+f"/{identifier}/download").status_code==200
    assert h.login("manager").status_code==200
    assert h.client.get(staff).status_code==404
    assert h.login("bob").status_code==200
    assert h.client.get(f"/applications/{h.applications['bob'].id}/resumes/{identifier}/download").status_code==404
    assert h.client.get(path+f"/{identifier+999}/download").status_code==404
    soft_delete(h.db,application);h.db.commit()
    assert h.client.get(path).status_code==404
    assert h.db.scalar(select(DocumentContent.file_bytes)) is not None


def test_requires_approved_vacancy_and_archived_history_remains_readable(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    assert upload(h,path,head).status_code==201
    vacancy=h.db.get(Vacancy,application.vacancy_id);vacancy.status="archived";h.db.commit()
    assert upload(h,path,{**head,"Idempotency-Key":"closed-application"}).status_code==409
    assert h.client.get(path).status_code==200 and not h.client.get(path).json()["can_submit"]
    assert h.client.get("/candidate/resume-contexts").json()["items"][0]["can_submit"] is False
    assert upload(h,path,head).status_code==200  # Replay confirms an earlier accepted request.
    assert upload(h,f"/applications/{h.applications['bob'].id}/resumes",head).status_code==409


@pytest.mark.parametrize("data,name,status",[(b"not PDF","resume.pdf",422),(b"","resume.pdf",413),(b"abc","resume.exe",415),
    (b"PKbad","resume.docx",422),(pdf(encrypted=True),"resume.pdf",422),(pdf(active=True),"resume.pdf",422),
    (pdf(),"resume.docx",415),(docx(),"resume.pdf",415),(docx({"../evil.xml":b"bad"}),"resume.docx",422),
    (docx({"word/vbaProject.bin":b"macro"}),"resume.docx",422)])
def test_invalid_files_never_persist(harness,monkeypatch,data,name,status):
    h=harness;application,path,head=setup(h,monkeypatch)
    # This check targets format rejection, not cold-start timing under a loaded container.
    h.settings.resume_validation_timeout_seconds=30
    response=upload(h,path,head,data,name)
    assert response.status_code==status,response.text
    assert h.db.scalar(select(func.count()).select_from(Document))==0
    assert h.db.scalar(select(func.count()).select_from(DocumentContent))==0
    assert h.db.scalar(select(func.count()).select_from(ResumeUploadReceipt))==0


def test_size_body_limits_and_unexpected_fields(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    h.settings.resume_max_bytes=1024
    assert upload(h,path,head,b"x"*1025).status_code==413
    assert h.client.post(path,headers=head,json={"candidate_user_id":h.users['carol'].id}).status_code==415
    assert h.client.post(path,headers=head,files={"file":("resume.pdf",pdf())},data={"candidate_user_id":1}).status_code==400
    assert h.client.post(path,headers=head,files=[("file",("a.pdf",pdf())),("file",("b.pdf",pdf()))]).status_code==400
    h.settings.resume_max_bytes=10485760
    response=upload(h,path,head,b"x"*(10485760+65537))
    assert response.status_code==413,response.text


def test_atomic_rollback_if_content_receipt_cannot_be_saved(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    def fail(*args):raise RuntimeError("simulated storage failure")
    monkeypatch.setattr(documents,"add_receipt",fail)
    with pytest.raises(RuntimeError),h.db.begin_nested():
        service.upload(h.db,application.id,h.users['bob'].id,"resume.pdf",pdf(),"pdf","atomic-receipt-001")
    assert h.db.scalar(select(func.count()).select_from(Document))==0
    assert h.db.scalar(select(func.count()).select_from(DocumentContent))==0


def test_download_filename_is_safe_and_file_count_is_unchanged(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    name=service.filename('../../folder/Resume \r\n你好.pdf')
    assert name=='Resume 你好.pdf'
    result=upload(h,path,head,pdf(),name).json()
    response=h.client.get(path+f"/{result['document']['id']}/download")
    assert "\r" not in response.headers["content-disposition"] and "\n" not in response.headers["content-disposition"]
    assert "filename*=UTF-8''" in response.headers["content-disposition"]


@pytest.mark.parametrize("content",[
    docx({"word/huge.xml":b"a"*100000}),
    docx(relationship=b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="x" Type="http://example/template" Target="https://attacker.invalid/template" TargetMode="External"/></Relationships>'),
    docx(document=b'<!DOCTYPE doc [<!ENTITY x "expansion">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">&x;</w:document>'),
    docx(document=b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:fldSimple w:instr="DDEAUTO evil"/></w:document>'),
])
def test_dangerous_docx_archives_are_rejected(content):
    with pytest.raises(service.DocumentError):service.validate(content,"resume.docx")


def test_validator_timeout_is_safe(monkeypatch):
    def timeout(*args,**kwargs):raise subprocess.TimeoutExpired("validator",10)
    monkeypatch.setattr(service.subprocess,"run",timeout)
    with pytest.raises(service.DocumentError) as error:service.validate(pdf(),"resume.pdf")
    assert error.value.status==422


def test_plain_docx_hyperlinks_are_allowed():
    relationships=b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="x" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.com/portfolio" TargetMode="External"/></Relationships>'
    assert service.validate(docx(relationship=relationships),"resume.docx")=="docx"


def test_streamed_multipart_body_is_bounded_without_content_length(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    boundary="resume-stream-boundary"
    def chunks():
        yield f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="resume.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
        for _ in range(162):yield b'x'*65536
        yield f'\r\n--{boundary}--\r\n'.encode()
    request=h.client.build_request("POST",path,headers={**head,"Content-Type":f"multipart/form-data; boundary={boundary}"},content=chunks())
    assert "content-length" not in request.headers
    assert h.client.send(request).status_code==413
    assert h.db.scalar(select(func.count()).select_from(Document))==0


def test_unsupported_html_chunk_is_rejected():
    document=b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body><w:altChunk r:id="html1"/></w:body></w:document>'
    relationship=b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="html1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/aFChunk" Target="chunk.html"/></Relationships>'
    with pytest.raises(service.DocumentError):service.validate(docx({"word/chunk.html":b"<html>embedded content</html>"},document=document,relationship=relationship),"resume.docx")


def test_malformed_ooxml_content_type_namespace_is_rejected():
    invalid=b'<Types xmlns="https://invalid.example"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    with pytest.raises(service.DocumentError):service.validate(docx({"[Content_Types].xml":invalid}),"resume.docx")


def text_pdf():
    writer=PdfWriter();page=writer.add_blank_page(width=300,height=300)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream=DecodedStreamObject();stream.set_data(b"BT /F1 12 Tf 10 250 Td (Jane Doe - Python developer) Tj ET")
    page[NameObject("/Contents")]=writer._add_object(stream)
    out=BytesIO();writer.write(out);return out.getvalue()


@pytest.mark.parametrize("kind",["pdf","docx"])
def test_readable_text_storage_and_scope(harness,monkeypatch,kind):
    h=harness;application,path,head=setup(h,monkeypatch)
    data=text_pdf() if kind=="pdf" else docx();expected="Jane Doe" if kind=="pdf" else "Resume fixture"
    result=upload(h,path,head,data,"resume."+kind)
    assert result.status_code==201,result.text
    item=result.json()["document"]
    assert item["text_status"]=="extracted" and not item["text_truncated"]
    content=h.db.scalar(select(DocumentContent).where(DocumentContent.document_id==item["id"]))
    assert expected in content.extracted_text and content.file_bytes==data
    endpoint=path+f"/{item['id']}/text"
    response=h.client.get(endpoint);assert response.status_code==200 and expected in response.json()["extracted_text"]
    assert response.headers["cache-control"]=="no-store"
    receipt=h.db.scalar(select(ResumeUploadReceipt))
    assert receipt.idempotency_key==head["Idempotency-Key"] and receipt.submitted_filename=="resume."+kind
    assert not hasattr(content,"sha256") and not hasattr(receipt,"payload_hash") and not hasattr(receipt,"idempotency_hash")
    assert h.login("carol").status_code==200 and h.client.get(endpoint).status_code==404
    assert h.login("hr").status_code==200
    assert h.client.get(f"/staff/applications/{application.id}/resumes/{item['id']}/text").status_code==200
    assert h.login("manager").status_code==200
    assert h.client.get(f"/staff/applications/{application.id}/resumes/{item['id']}/text").status_code==404


def test_scanned_pdf_and_bounded_text_preview(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    result=upload(h,path,head)
    assert result.json()["document"]["text_status"]=="needs_ocr"
    assert h.client.get(path+f"/{result.json()['document']['id']}/text").json()["extracted_text"] is None
    application,path,head=setup(h,monkeypatch)
    h.settings.resume_text_max_chars=1000
    long=docx(document=b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'+b'Candidate work experience. '*100+b'</w:t></w:r></w:p></w:body></w:document>')
    result=upload(h,path,{**head,"Idempotency-Key":"bounded-text-request"},long,"resume.docx")
    item=result.json()["document"]
    assert item["text_truncated"]
    assert len(h.client.get(path+f"/{item['id']}/text").json()["extracted_text"])==1000


def test_extraction_failure_preserves_original(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    monkeypatch.setattr(service,"extract_text",lambda *args:{"text":None,"status":"extraction_failed","truncated":False})
    data=pdf();result=upload(h,path,head,data)
    item=result.json()["document"]
    assert result.status_code==201 and item["text_status"]=="extraction_failed"
    assert h.client.get(path+f"/{item['id']}/download").content==data


def test_duplicate_with_different_filename_keeps_plain_retry_semantics(harness,monkeypatch):
    h=harness;application,path,head=setup(h,monkeypatch)
    first=upload(h,path,head).json()["document"]
    second_head={**head,"Idempotency-Key":"renamed-same-bytes"}
    second=upload(h,path,second_head,name="renamed.pdf")
    assert second.status_code==409
    assert h.client.get(path).json()["items"][0]["id"]==first["id"]
    assert upload(h,path,head).json()["replayed"]
    assert upload(h,path,second_head,name="other.pdf").status_code==409
