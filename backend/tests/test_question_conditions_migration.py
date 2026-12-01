"""Populated forward upgrade and immutable multi-condition database guards."""
from pathlib import Path
import secrets
from unittest.mock import patch
from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine,text
from sqlalchemy.exc import IntegrityError
from app.db import session as database


def test_populated_0011_upgrade_preserves_publication_and_supports_conditions(postgres_engine):
    schema="question_conditions_"+secrets.token_hex(6)
    with postgres_engine.begin() as db:db.execute(text('CREATE SCHEMA "'+schema+'"'))
    url=postgres_engine.url.update_query_dict({"options":"-csearch_path="+schema})
    engine=create_engine(url,hide_parameters=True)
    config=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    try:
        with patch.object(database,"get_database_url",lambda:url):command.upgrade(config,"0011_mandatory_questionnaires")
        with engine.begin() as db:
            uid=db.scalar(text("INSERT INTO users(email,password_hash) VALUES ('migration-questions@example.com','unused') RETURNING id"))
            vid=db.scalar(text("INSERT INTO vacancies(title) VALUES ('Migration role') RETURNING id"))
            cid=db.scalar(text("SELECT id FROM vacancy_configurations WHERE vacancy_id=:v"),{"v":vid})
            if cid is None:
                cid=db.scalar(text("INSERT INTO vacancy_configurations(vacancy_id,version,title,created_by) VALUES (:v,1,'Migration role',:u) RETURNING id"),{"v":vid,"u":uid})
            rid=db.scalar(text("INSERT INTO eligibility_rules(configuration_id,position,name,requirement) VALUES (:c,0,'Arrangement','Full-time AND onsite') RETURNING id"),{"c":cid})
            flag_rule=db.scalar(text("INSERT INTO eligibility_rules(configuration_id,position,name,requirement) VALUES (:c,1,'Unclear','Ambiguous requirement') RETURNING id"),{"c":cid})
            jid=db.scalar(text("INSERT INTO processing_jobs(requested_by_id,vacancy_id,task_type,payload,payload_hash,idempotency_hash,max_attempts) VALUES (:u,:v,'questionnaire.generate','{}','migration-payload','migration-idempotency',3) RETURNING id"),{"u":uid,"v":vid})
            qid=db.scalar(text("INSERT INTO questionnaires(job_id,configuration_id,source_revision,created_by,stale_at_completion) VALUES (:j,:c,1,:u,false) RETURNING id"),{"j":jid,"c":cid,"u":uid})
            itemid=db.scalar(text("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question) VALUES (:q,:c,:r,'question','Original published question?') RETURNING id"),{"q":qid,"c":cid,"r":rid})
            flagid=db.scalar(text("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,review_reason) VALUES (:q,:c,:r,'review_flag','Original review reason') RETURNING id"),{"q":qid,"c":cid,"r":flag_rule})
            db.execute(text("UPDATE questionnaires SET status='published',published_by=:u,published_at=now() WHERE id=:q"),{"u":uid,"q":qid})
            before=dict(db.execute(text("SELECT * FROM questionnaires WHERE id=:q"),{"q":qid}).mappings().one())
            before_items={row["id"]:dict(row) for row in db.execute(text("SELECT * FROM questionnaire_items WHERE questionnaire_id=:q"),{"q":qid}).mappings()}
        with patch.object(database,"get_database_url",lambda:url):
            command.upgrade(config,"head");command.check(config)
        with engine.begin() as db:
            after=dict(db.execute(text("SELECT * FROM questionnaires WHERE id=:q"),{"q":qid}).mappings().one());assert before==after
            row=db.execute(text("SELECT * FROM questionnaire_items WHERE id=:i"),{"i":itemid}).mappings().one()
            assert row["question"]=="Original published question?" and row["position"]==1 and row["combination"]=="all"
            assert all(row[key]==value for key,value in before_items[itemid].items())
            flag=db.execute(text("SELECT * FROM questionnaire_items WHERE id=:i"),{"i":flagid}).mappings().one()
            assert flag["review_reason"]=="Original review reason" and flag["position"]==0 and flag["combination"] is None
            assert all(flag[key]==value for key,value in before_items[flagid].items())
            jid2=db.scalar(text("INSERT INTO processing_jobs(requested_by_id,vacancy_id,task_type,payload,payload_hash,idempotency_hash,max_attempts) VALUES (:u,:v,'questionnaire.generate','{}','second-payload','second-idempotency',3) RETURNING id"),{"u":uid,"v":vid})
            draft=db.scalar(text("INSERT INTO questionnaires(job_id,configuration_id,source_revision,created_by,stale_at_completion) VALUES (:j,:c,1,:u,false) RETURNING id"),{"j":jid2,"c":cid,"u":uid})
            for pos,question in [(1,"Can you accept full-time work?"),(2,"Can you work onsite?")]:
                db.execute(text("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question,position,combination) VALUES (:q,:c,:r,'question',:t,:p,'all')"),{"q":draft,"c":cid,"r":rid,"t":question,"p":pos})
        invalids=[
            ("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question,position,combination) VALUES (:q,:c,:r,'question','Different policy?',3,'any')",draft),
            ("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,review_reason,position) VALUES (:q,:c,:r,'review_flag','Flag conflict',0)",draft),
            ("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question,position,combination) VALUES (:q,:c,:r,'question','  CAN YOU WORK ONSITE? ',3,'all')",draft),
            ("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question,position,combination) VALUES (:q,:c,:r,'question','Sixth condition?',6,'all')",draft),
            ("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question,position,combination) VALUES (:q,:c,:r,'question','New published condition?',2,'all')",qid),
            ("UPDATE questionnaire_items SET question='Modified' WHERE questionnaire_id=:q",draft),
        ]
        for statement,parent in invalids:
            with pytest.raises(IntegrityError),engine.begin() as db:db.execute(text(statement),{"q":parent,"c":cid,"r":rid})
    finally:engine.dispose()
