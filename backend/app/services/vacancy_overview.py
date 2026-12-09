"""Read-only vacancy overview for administrators: candidate preview, mandatory questions and interview questions.

Unlike the staff studio this is not assignment-scoped (administrators see every vacancy listed in
Administration) and it never starts jobs or exposes private drafting inputs.
"""
from app.core.datetime_display import display_datetime
from app.crud import drafting as drafting_store, questionnaires as questionnaire_store, vacancies as vacancy_store
from app.services import questionnaires, vacancies


def interview_view(record):
    data = record.data or {}
    return {"id": record.id, "application_id": record.application_id, "saved": record.saved_by is not None,
        "saved_by": record.saved_by, "saved_at": display_datetime(record.saved_at),
        "created_at": display_datetime(record.created_at),
        "questions": data.get("questions", []), "assumptions": data.get("assumptions", [])}


def overview(db, vacancy_id, version_id=None):
    vacancy = vacancies.administered(db, vacancy_id)
    configs = vacancy_store.configurations(db, vacancy.id)
    result = {**vacancies.vacancy_view(db, vacancy, full=False),
        "versions": [{"id": c.id, "version": c.version, "status": c.status} for c in configs]}
    if version_id is None:
        # What candidates see (approved) first, otherwise the draft being prepared.
        chosen = next((c for c in configs if c.status == "approved"), None) or next(iter(configs), None)
    else:
        chosen = next((c for c in configs if c.id == version_id), None)
        if chosen is None:
            raise vacancies.VacancyError(404, "Configuration not found")
    if chosen is None:
        return {**result, "configuration": None, "rules": [], "questionnaire": None, "interview_sets": [], "criterion_names": {}}
    record = questionnaire_store.published(db, chosen.id) or next(iter(questionnaire_store.sets(db, chosen.id)), None)
    return {**result, "configuration": vacancies.version_view(db, chosen),
        "rules": [rule.model_dump() for rule in questionnaires.rules(db, chosen.id)],
        "questionnaire": questionnaires.questionnaire_view(db, record) if record else None,
        "interview_sets": [interview_view(row) for row in drafting_store.sets_for(db, chosen.id)],
        # Interview questions cite scorecard criteria by id; names let the page label them.
        "criterion_names": {str(c.id): c.name for c in vacancy_store.criteria(db, chosen.id)}}
