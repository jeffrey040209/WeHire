"""Read-only tool domain boundary. Every call rechecks current staff assignment."""

from types import SimpleNamespace
from app.crud import (
    dashboard as dashboard_store,
    assistant_reads as store,
    jobs as job_store,
    vacancies as vacancy_store,
    questionnaires as questionnaire_store,
    documents as document_store,
    evidence as evidence_store,
)
from app.core.datetime_display import display_datetime
from app.services import dashboard, documents, review, eligibility, assessments, jobs, assistant_attachments


def application_url(vacancy_id, application_id):
    """Opens the resume workspace on this application, not just its vacancy."""
    return f"/staff/resumes?vacancy_id={vacancy_id}&application_id={application_id}"


def reference(kind, identifier, vacancy_id, label):
    return {
        "id": f"{kind}:{identifier}",
        "vacancy_id": vacancy_id,
        "label": label,
        "url": (
            f"/staff/vacancies?id={vacancy_id}"
            if kind == "vacancy"
            else application_url(vacancy_id, identifier)
        ),
    }


def scope_reference(db, user_id, kind="metrics"):
    identifiers = sorted(v.id for v in dashboard_store.vacancies(db, user_id))
    return {
        "id": f"{kind}:self",
        "label": "Workspace metrics" if kind == "metrics" else "My assigned vacancies",
        "url": "/staff" if kind == "metrics" else "/staff/vacancies",
        "scope_hash": jobs.digest(",".join(map(str, identifiers))),
    }


def compare(db, user_id, args):
    """Neutral side-by-side evidence for one vacancy. No staff decisions (avoids anchoring), DISC/IQ or hiring advice."""
    auth = SimpleNamespace(user=job_store.user(db, user_id))
    items, refs, vacancy_ids, configs = [], [], set(), set()
    for identifier in args.application_ids:
        app = documents.owned(db, identifier, user_id, staff=True)
        vacancy = dashboard.vacancy(db, user_id, app.vacancy_id)
        vacancy_ids.add(vacancy.id)
        detail = review.view(db, auth, app.id)
        configs.add(detail["configuration_id"])
        calculation = detail["calculation"] or {}
        names = {c["criterion_id"]: c["name"] for c in calculation.get("criteria", [])}
        current = detail["recommendation"]
        items.append({
            "application_id": app.id,
            "review_category": detail["category"],
            "processing_issue": detail["technical_issue"] or detail["outdated"],
            "rubric_points": calculation.get("final_total") or calculation.get("earned_points"),
            "scoring_status": calculation.get("status"),
            "criteria": [{"name": c["name"], "weight": c["weight"], "rating": c.get("rating"),
                "points": c.get("points"), "state": c.get("state")} for c in calculation.get("criteria", [])],
            "recommendation_rationale": current["rationale"] if current else None,
            "strengths": [item["explanation"] for item in (current or {}).get("strengths", [])][:5],
            "gaps": [{"criterion": names.get(item["criterion_id"], "Criterion"), "significance": item["significance"],
                "explanation": item["explanation"]} for item in (current or {}).get("gaps", [])][:6],
            "mandatory_requirements": detail["eligibility"]["current"]["state"],
        })
        refs.append(reference("application", app.id, vacancy.id, f"Application {app.id}"))
    if len(vacancy_ids) != 1:
        raise jobs.JobError(422, "Compare applications from one vacancy")
    return {"items": items, "same_scorecard": len(configs) == 1,
        "notice": None if len(configs) == 1 else "Applications use different scorecard versions; points are not directly comparable.",
        "basis": "Rubric points measure resume evidence against weighted criteria. They are not hiring probabilities, and staff decide outcomes."}, refs


def read(db, user_id, name, args):
    dashboard.staff(db, user_id)
    refs = []
    if name == "compare_applications":
        return compare(db, user_id, args)
    if name == "get_dashboard_metrics":
        value = dashboard.metrics(db, user_id, args)
        return value, [scope_reference(db, user_id)]
    if name == "list_my_vacancies":
        rows = dashboard_store.vacancies(db, user_id)
        return {
            "total": len(rows),
            "items": [
                {"id": v.id, "title": v.title, "status": v.status}
                for v in rows[args.offset : args.offset + args.limit]
            ],
        }, [scope_reference(db, user_id, "scope")] + [
            reference("vacancy", v.id, v.id, v.title)
            for v in rows[args.offset : args.offset + args.limit]
        ]
    if hasattr(args, "application_id"):
        app = documents.owned(db, args.application_id, user_id, staff=True)
        vacancy = dashboard.vacancy(db, user_id, app.vacancy_id)
        refs = [reference("application", app.id, vacancy.id, f"Application {app.id}")]
        auth = SimpleNamespace(user=job_store.user(db, user_id))
        if name == "get_application_attachments":
            value, attachments = assistant_attachments.listing(db, user_id, args)
            return value, [*refs, *attachments]
        if name == "get_eligibility_results":
            return eligibility.staff(db, app.id, user_id), refs
        if name == "get_assessment_summary":
            value = assessments.listing(db, app.id, user_id, staff=True)
            return {"separate_from_suitability": True, "reports": value}, refs
        detail = review.view(db, auth, app.id)
        if name == "get_application_summary":
            value = {
                key: detail[key]
                for key in [
                    "application_id",
                    "configuration_id",
                    "category",
                    "technical_issue",
                    "calculation",
                    "eligibility",
                ]
            }
            value["resumes"] = [
                {
                    "id": d.id,
                    "version": d.version,
                    "text_status": d.text_status,
                    "created_at": display_datetime(d.created_at),
                }
                for d in document_store.versions(db, app.id)
            ]
            value["processing"] = [
                {
                    "id": j.id,
                    "task_type": j.task_type,
                    "status": j.status,
                    "failure_reason": jobs.FAILURE_MESSAGES.get(j.failure_code),
                }
                for j in store.jobs(db, vacancy.id)
                if j.application_id == app.id
            ]
            return value, refs
        if name == "get_recommendation_history":
            return {
                key: detail[key]
                for key in ["recommendation", "recommendations", "decisions"]
            }, refs
        if name == "get_screening_evidence":
            versions = document_store.versions(db, app.id)
            runs = evidence_store.runs(db, versions[0].id) if versions else []
            screening = (
                review.store.screening(db, detail["screening_result_id"])
                if detail["screening_result_id"]
                else None
            )
            run = (
                next((v for v in runs if v.id == screening.extraction_id), None)
                if screening
                else next(iter(runs), None)
            )
            return {
                "calculation": detail["calculation"],
                "screening_result_id": detail["screening_result_id"],
                "technical_issue": detail["technical_issue"],
                "outdated": detail["outdated"],
                "extraction_id": run.id if run else None,
                "document_id": run.document_id if run else None,
                "facts": (
                    [
                        {
                            "id": f.id,
                            "category": f.category,
                            "fields": f.fields,
                            "citations": f.citations,
                        }
                        for f in evidence_store.facts(db, run.id)
                    ]
                    if run
                    else []
                ),
                "sources": (
                    [
                        {"id": s.id, "location": s.location, "text": s.text}
                        for s in evidence_store.sources(db, run.id)
                    ]
                    if run
                    else []
                ),
            }, refs
        raise jobs.JobError(422, "Unsupported read tool")
    vacancy = dashboard.vacancy(db, user_id, args.vacancy_id)
    refs = [reference("vacancy", vacancy.id, vacancy.id, vacancy.title)]
    if name == "get_processing_status":
        return {
            "items": [
                {
                    "id": j.id,
                    "task_type": j.task_type,
                    "status": j.status,
                    "failure_reason": jobs.FAILURE_MESSAGES.get(j.failure_code),
                }
                for j in store.jobs(db, vacancy.id)
            ],
            "limit": 20,
        }, refs
    if name == "list_applications":
        rows, total = store.applications(
            db, vacancy.id, args.recommendation, args.decision, args.limit, args.offset
        )
        return {
            "total": total,
            "items": [
                {"application_id": a.id, "created_at": display_datetime(a.created_at)}
                for a in rows
            ],
            "limit": args.limit,
            "offset": args.offset,
        }, refs + [
            reference("application", a.id, vacancy.id, f"Application {a.id}")
            for a in rows
        ]
    if name == "get_vacancy_details":
        configs = vacancy_store.configurations(db, vacancy.id)
        approved = next((c for c in configs if c.status == "approved"), None)
        questionnaire = (
            questionnaire_store.published(db, approved.id) if approved else None
        )
        return {
            "id": vacancy.id,
            "title": vacancy.title,
            "status": vacancy.status,
            "approved_configuration_id": approved.id if approved else None,
            "role": (
                {
                    key: getattr(approved, key)
                    for key in [
                        "title",
                        "jd",
                        "responsibilities",
                        "seniority",
                        "location",
                        "employment_type",
                    ]
                }
                if approved
                else None
            ),
            "criteria": (
                [
                    {
                        "id": c.id,
                        "name": c.name,
                        "description": c.description,
                        "weight": str(c.weight),
                        "anchors": [
                            {"rating": a.rating, "description": a.description}
                            for a in vacancy_store.anchors(db, c.id)
                        ],
                    }
                    for c in vacancy_store.criteria(db, approved.id)
                ]
                if approved
                else []
            ),
            "rules": (
                [
                    {"id": v.id, "name": v.name, "requirement": v.requirement}
                    for v in vacancy_store.rules(db, approved.id)
                ]
                if approved
                else []
            ),
            "published_questions": (
                [
                    {
                        "rule_id": q.rule_id,
                        "question": q.question,
                        "kind": q.kind,
                        "combination": q.combination,
                    }
                    for q in questionnaire_store.items(db, questionnaire.id)
                ]
                if questionnaire
                else []
            ),
        }, refs
    raise jobs.JobError(422, "Unsupported read tool")
