"""Retired-field compatibility and populated forward-migration coverage."""
import json
import secrets
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine,inspect,select,text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import session as database
from app.models import User,Role,UserRole,Vacancy,VacancyConfiguration,VacancyAssignment,Application,Document,DocumentContent,ProcessingJob,JobResult,EvidenceExtraction,LLMCall
from app.schemas.scorecard import GenerationSnapshot,GenerationResult,Proposal
from app.schemas.evidence import ExtractionSnapshot,ExtractionResult,Evidence,SourceSegment
from app.services import jobs
from test_scorecards import snapshot as card_snapshot,output as card_output
from test_evidence import snapshot as evidence_snapshot,output as evidence_output


def examples():
    card=card_snapshot().model_dump()
    evidence=evidence_snapshot().model_dump()
    return [(GenerationSnapshot,card),(ExtractionSnapshot,evidence),
        (GenerationResult,{"proposal":card_output(),"provider":"alibaba","model":"synthetic-model",
            "source_revision":1,"configuration_id":1,"model_calls":1}),
        (ExtractionResult,{**{key:evidence[key] for key in ("document_id","document_version","application_id",
            "configuration_id","source_revision","parser_version","provider","model")},
            "segments":[SourceSegment(key="s000001",location="pdf/page/1",page=1,text="Python developer").model_dump()],
            "evidence":evidence_output(),"model_calls":1})]


@pytest.mark.parametrize("model,payload",examples())
def test_only_retired_top_level_keys_are_tolerated(model,payload):
    historical={**payload,"prompt_version":"old-prompt","schema_version":"old-schema"}
    result=model.model_validate(historical).model_dump(mode="json")
    assert "prompt_version" not in result and "schema_version" not in result
    assert historical["prompt_version"]=="old-prompt"  # Read compatibility never rewrites stored JSON.
    with pytest.raises(ValidationError):model.model_validate({**historical,"unexpected_field":True})
    assert "prompt_version" not in model.model_json_schema()["properties"]
    assert "schema_version" not in model.model_json_schema()["properties"]
    if model in {ExtractionSnapshot,ExtractionResult}:assert result["parser_version"]=="source-parser-v1"


@pytest.mark.parametrize("model,payload",[(Proposal,card_output()),(Evidence,evidence_output())])
def test_model_outputs_do_not_accept_retired_metadata(model,payload):
    with pytest.raises(ValidationError):model.model_validate({**payload,"prompt_version":"not part of model output"})


def test_populated_upgrade_preserves_results_files_and_accounting(postgres_engine):
    # Own new schema inside the dedicated test DB, never a development schema/reset.
    schema="remove_versions_"+secrets.token_hex(6)
    with postgres_engine.begin() as connection:connection.execute(text('CREATE SCHEMA "'+schema+'"'))
    url=postgres_engine.url.update_query_dict({"options":"-csearch_path="+schema})
    engine=create_engine(url,hide_parameters=True)
    config=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    try:
        with patch.object(database,"get_database_url",lambda:url):
            command.upgrade(config,"0009_resume_evidence")
        with Session(engine) as db:
            user=User(email="migration@example.com",password_hash="synthetic-only")
            vacancy=Vacancy(title="Retained role");db.add_all([user,vacancy]);db.flush()
            role=db.scalar(select(Role).where(Role.name=="hr"))
            if role is None:role=Role(name="hr");db.add(role);db.flush()
            db.add_all([UserRole(user_id=user.id,role_id=role.id),VacancyAssignment(user_id=user.id,vacancy_id=vacancy.id)])
            # Raw SQL: the 0009 schema predates later configuration columns in the current ORM model.
            configuration=SimpleNamespace(id=db.scalar(text("""INSERT INTO vacancy_configurations(vacancy_id,version,title,created_at)
                VALUES (:vacancy,1,'Retained role','2024-01-02T03:04:05+00:00') RETURNING id"""),{"vacancy":vacancy.id}))
            application=Application(candidate_user_id=user.id,vacancy_id=vacancy.id);db.add(application);db.flush()
            document=Document(application_id=application.id,configuration_id=configuration.id,version=1,
                original_filename="original.pdf",file_type="pdf",media_type="application/pdf",size_bytes=9,
                uploaded_by=user.id,validation_version="validation-v1",security_status="validated_unscanned",
                text_status="extracted",text_truncated=False,extraction_version="source-parser-v1")
            db.add(document);db.flush()
            db.add(DocumentContent(document_id=document.id,file_bytes=b"original!",extracted_text="Python developer"))
            payload={**card_snapshot().model_dump(),"prompt_version":"old-prompt","schema_version":"old-schema"}
            job=ProcessingJob(requested_by_id=user.id,vacancy_id=vacancy.id,task_type="scorecard.generate",
                payload=payload,payload_hash="migration-source",idempotency_hash="migration-key",status="succeeded",max_attempts=3)
            db.add(job);db.flush()
            saved={"proposal":card_output(),"provider":"alibaba","model":"synthetic-model","source_revision":1,
                "configuration_id":configuration.id,"model_calls":1,"prompt_version":"old-prompt","schema_version":"old-schema"}
            db.add(JobResult(job_id=job.id,data=saved))
            params={"job":job.id,"config":configuration.id,"document":document.id}
            call_id=db.scalar(text("""INSERT INTO llm_calls(job_id,attempt,agent_name,call_number,call_purpose,
                configuration_id,source_revision,provider,requested_model,prompt_version,schema_version)
                VALUES (:job,1,'scorecard_drafting',1,'generation',:config,1,'alibaba','synthetic-model','old-prompt','old-schema') RETURNING id"""),params)
            db.execute(text("""UPDATE llm_calls SET input_tokens=100,output_tokens=25,total_tokens=125,
                response_received_at=now(),completed_at=now(),status='completed',validation_status='passed' WHERE id=:id"""),{"id":call_id})
            extraction_id=db.scalar(text("""INSERT INTO evidence_extractions(job_id,document_id,document_version,parser_version,
                prompt_version,schema_version,provider,model,superseded_at_completion)
                VALUES (:job,:document,1,'source-parser-v1','old-prompt','old-schema','alibaba','synthetic-model',false) RETURNING id"""),params)
            ids=(user.id,job.id,document.id,configuration.id)
            db.commit()
        with patch.object(database,"get_database_url",lambda:url):
            command.upgrade(config,"head")
            command.check(config)
        for table in ("llm_calls","evidence_extractions"):
            names={column["name"] for column in inspect(engine).get_columns(table)}
            assert not names.intersection({"prompt_version","schema_version"})
        with Session(engine) as db:
            user_id,job_id,doc_id,config_id=ids
            assert db.scalar(select(DocumentContent.file_bytes).where(DocumentContent.document_id==doc_id))==b"original!"
            assert db.get(Document,doc_id).version==1 and db.get(VacancyConfiguration,config_id).version==1
            kept=db.get(VacancyConfiguration,config_id)
            assert kept.created_at.isoformat()=="2024-01-02T03:04:05+00:00" and kept.deleted_at is None
            assert (kept.work_mode,kept.salary_min,kept.salary_currency,kept.salary_period)==("",None,"MYR","month")
            assert db.get(EvidenceExtraction,extraction_id).parser_version=="source-parser-v1"
            call=db.get(LLMCall,call_id);assert call.total_tokens==125 and call.status=="completed"
            assert db.get(ProcessingJob,job_id).payload["prompt_version"]=="old-prompt"
            assert db.scalar(select(JobResult).where(JobResult.job_id==job_id)).data==saved
            response=jobs.status(db,SimpleNamespace(user=db.get(User,user_id)),job_id)
            assert "prompt_version" not in response["result"] and "schema_version" not in response["result"]
            assert "prompt_version" not in response["llm_calls"][0] and response["llm_usage"]["reported_totals"]["total_tokens"]==125
        with pytest.raises(IntegrityError),engine.begin() as connection:
            connection.execute(text("UPDATE llm_calls SET total_tokens=126 WHERE id=:id"),{"id":call_id})
        with pytest.raises(IntegrityError),engine.begin() as connection:
            connection.execute(text("UPDATE evidence_extractions SET model='changed' WHERE id=:id"),{"id":extraction_id})
    finally:engine.dispose()


def test_non_ai_job_results_remain_unchanged():
    data={"doubled":4,"extra_legacy_detail":"preserved"}
    result=SimpleNamespace(data=data)
    assert jobs.stored_result(SimpleNamespace(task_type="retired-demo-task",status="succeeded"),result) is data
    assert jobs.stored_result(SimpleNamespace(task_type="retired-demo-task",status="failed"),result) is None
