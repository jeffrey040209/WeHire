"""Forward upgrade pins original resume requirements without rewriting prior records."""
from pathlib import Path
import secrets
from unittest.mock import patch
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine,text
from app.db import session as database


def test_legacy_resume_binding_and_unbound_history_are_preserved(postgres_engine):
    schema="eligibility_upgrade_"+secrets.token_hex(5)
    with postgres_engine.begin() as db:db.execute(text('CREATE SCHEMA "'+schema+'"'))
    url=postgres_engine.url.update_query_dict({"options":"-csearch_path="+schema})
    engine=create_engine(url,hide_parameters=True);config=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    try:
        with patch.object(database,"get_database_url",lambda:url):command.upgrade(config,"0012_question_conditions")
        with engine.begin() as db:
            uid=db.scalar(text("INSERT INTO users(email,password_hash) VALUES ('legacy-eligibility@example.com','unused') RETURNING id"))
            other=db.scalar(text("INSERT INTO users(email,password_hash) VALUES ('legacy-no-resume@example.com','unused') RETURNING id"))
            vid=db.scalar(text("INSERT INTO vacancies(title) VALUES ('Retained role') RETURNING id"))
            configs=[]
            for n in [1,2]:
                cid=db.scalar(text("INSERT INTO vacancy_configurations(vacancy_id,version,title,created_by) VALUES (:v,:n,'Approved role',:u) RETURNING id"),{"v":vid,"n":n,"u":uid})
                db.execute(text("UPDATE vacancy_configurations SET status='approved',approved_by=:u,approved_at=now() WHERE id=:c"),{"u":uid,"c":cid});configs.append(cid)
            app=db.scalar(text("INSERT INTO applications(candidate_user_id,vacancy_id) VALUES (:u,:v) RETURNING id"),{"u":uid,"v":vid})
            unbound=db.scalar(text("INSERT INTO applications(candidate_user_id,vacancy_id) VALUES (:u,:v) RETURNING id"),{"u":other,"v":vid})
            for n,cid in enumerate(configs,1):
                db.execute(text("""INSERT INTO documents(application_id,configuration_id,version,original_filename,file_type,media_type,size_bytes,uploaded_by,validation_version,security_status,text_status,text_truncated,extraction_version)
                    VALUES (:a,:c,:n,'synthetic.pdf','pdf','application/pdf',9,:u,'resume-v1','validated_unscanned','extracted',false,'source-parser-v1')"""),{"a":app,"c":cid,"n":n,"u":uid})
            before=[dict(row) for row in db.execute(text("SELECT * FROM documents ORDER BY id")).mappings()]
            applications=[dict(row) for row in db.execute(text("SELECT * FROM applications ORDER BY id")).mappings()]
        with patch.object(database,"get_database_url",lambda:url):command.upgrade(config,"head");command.check(config)
        with engine.begin() as db:
            bindings=list(db.execute(text("SELECT * FROM application_screening_contexts")).mappings())
            assert len(bindings)==1 and bindings[0]["application_id"]==app and bindings[0]["configuration_id"]==configs[0]
            assert bindings[0]["basis"]=="legacy_resume" and bindings[0]["bound_by"]==uid
            assert db.scalar(text("SELECT count(*) FROM application_screening_contexts WHERE application_id=:a"),{"a":unbound})==0
            assert before==[dict(row) for row in db.execute(text("SELECT * FROM documents ORDER BY id")).mappings()]
            assert applications==[dict(row) for row in db.execute(text("SELECT * FROM applications ORDER BY id")).mappings()]
    finally:engine.dispose()
