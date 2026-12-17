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
from app.services import dashboard, documents, review, eligibility, assessments, jobs, assistant_attachments, scoring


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


# Criterion ratings are 0-4 in half steps (app.schemas.matching.Rating); points = weight x rating / 4.
RATING_SCALE = ("Each criterion is rated 0-4 in half steps (write as n/4, e.g. 3/4 or 3.5/4). A half rating "
    "fully meets the lower level with part of the higher one; points = weight x rating / 4.")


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
    return {"items": items, "rating_scale": RATING_SCALE, "same_scorecard": len(configs) == 1,
        "notice": None if len(configs) == 1 else "Applications use different scorecard versions; points are not directly comparable.",
        "basis": "Rubric points measure resume evidence against weighted criteria. They are not hiring probabilities, and staff decide outcomes."}, refs


def paging(total, args):
    following = args.offset + args.limit
    return {"limit": args.limit, "offset": args.offset, "has_more": following < total,
        "next_offset": following if following < total else None}


def applications(db, user_id, args):
    """One vacancy, or (vacancy_id omitted) every assigned vacancy in a single call."""
    vacancies = (dashboard_store.vacancies(db, user_id) if args.vacancy_id is None
        else [dashboard.vacancy(db, user_id, args.vacancy_id)])
    titles = {v.id: v.title for v in vacancies}
    rows, total = (store.applications(db, titles, args.recommendation, args.decision, args.limit, args.offset)
        if titles else ([], 0))
    items = [{"application_id": row["id"], "vacancy_id": row["vacancy_id"], "vacancy_title": row["vacancy_title"],
        "recommendation": row["recommendation"], "decision": row["decision"],
        "rubric_points": (row["calculation"] or {}).get("final_total"),
        "created_at": display_datetime(row["created_at"])} for row in rows]
    shown = {row["vacancy_id"] for row in rows} | ({args.vacancy_id} if args.vacancy_id else set())
    refs = ([scope_reference(db, user_id, "scope")] if args.vacancy_id is None else []) + [
        reference("vacancy", identifier, identifier, titles[identifier]) for identifier in sorted(shown)] + [
        reference("application", row["id"], row["vacancy_id"], f"Application {row['id']}") for row in rows]
    return {"scope": "all_assigned_vacancies" if args.vacancy_id is None else "one_vacancy",
        "vacancies_searched": len(titles),
        "filters": {"recommendation": args.recommendation, "decision": args.decision},
        "total": total, "items": items, **paging(total, args)}, refs


def current_decision(detail):
    latest = max(detail.get("decisions") or [], key=lambda item: item["id"], default=None)
    if latest is None:
        return {"outcome": "not_reviewed"}
    return {"outcome": latest["outcome"], "decided_at": latest["created_at"],
        "inputs_changed_since": latest.get("inputs_changed", False)}


def calculation_summary(calculation, *, evidence=False, sources=None):
    """Totals and per-criterion ratings; evidence adds the explanation, the meaning of the awarded
    rating and cited quotes. The full anchor scale lives in get_vacancy_details."""
    if not calculation:
        return None
    value = {key: calculation.get(key) for key in
        ("status", "final_total", "earned_points", "assessed_weight", "unresolved_weight")}
    criteria = []
    for criterion in calculation.get("criteria", []):
        item = {key: criterion.get(key) for key in ("name", "weight", "rating", "points", "state")}
        if evidence:
            item.update(
                description=criterion.get("description"),
                explanation=criterion.get("explanation"),
                rating_meaning=scoring.rating_meaning(criterion.get("anchors"), criterion.get("rating")),
                citations=[{"quote": cite.get("quote"), "location": (sources or {}).get(cite.get("source_id"))}
                    for cite in (criterion.get("citations") or [])[:6]],
            )
        criteria.append(item)
    value["rating_scale"] = RATING_SCALE
    value["criteria"] = criteria
    return value


def facts_summary(facts, sources):
    """Every skill name in one line plus the other extracted facts (experience, projects, education)."""
    skills = sorted({str(f.fields.get("name")) for f in facts if f.category == "skills" and f.fields.get("name")})
    others = [f for f in facts if f.category != "skills"]
    return {
        "skills": ", ".join(skills) or None,
        "facts": [{"category": f.category, "fields": f.fields,
            "quotes": [cite.get("quote") for cite in (f.citations or [])[:2]],
            "location": sources.get(((f.citations or [{}])[0]).get("source_id"))} for f in others[:25]],
        "facts_total": len(others),
    }


def eligibility_summary(eligibility):
    current = (eligibility or {}).get("current") or {}
    return {"state": current.get("state"), "counts": current.get("counts"),
        "rules": [{"name": rule.get("name"), "state": rule.get("state")} for rule in current.get("rules", [])],
        "requirements_changed": (eligibility or {}).get("requirements_changed")}


def result_reference(application_id, vacancy_id, kind):
    return {"type": "result", "id": f"result:{kind}:{application_id}", "application_id": application_id,
        "vacancy_id": vacancy_id, "kind": kind, "label": f"Application {application_id} {kind.upper()} result"}


def assessment_summary(value):
    """Scores, commentary and results only; raw answer sheets and per-question marks stay in the UI."""
    disc, iq = value.get("builtin_disc"), value.get("builtin_iq")
    scores = (disc or {}).get("scores") or {}
    return {
        "completion": value.get("completion"),
        "disc": None if not disc else {
            "submitted_at": disc.get("submitted_at"), "reused_from_another_application": disc.get("reused", False),
            "factors": [{key: factor[key] for key in ("factor", "name", "percentage", "level") if key in factor}
                for factor in scores.get("factors", [])],
            "high_factors": scores.get("high_factors"),
            "interpretation": scores.get("interpretation"), "validated": scores.get("validated"),
            "commentary": disc.get("commentary"),
            "commentary_status": (disc.get("report_job") or {}).get("status"),
        },
        "iq": None if not iq else {
            "submitted_at": iq.get("submitted_at"), "reused_from_another_application": iq.get("reused", False),
            "result": iq.get("result"),
        },
        "uploaded_reports": [{
            "kind": item.get("kind"), "provider": item.get("provider"), "version": item.get("version"),
            "status": item.get("status"), "report_status": item.get("report_status"), "created_at": item.get("created_at"),
            "summary": (item.get("explanation") or {}).get("summary_sentences"),
            "limitations": (item.get("explanation") or {}).get("limitations"),
        } for item in value.get("items", [])[:10]],
    }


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
        page = rows[args.offset : args.offset + args.limit]
        counts = store.vacancy_counts(db, [v.id for v in page])
        return {
            "total": len(rows),
            "items": [
                {"id": v.id, "title": v.title, "status": v.status,
                    "applications": counts.get(v.id, (0, 0))[0], "not_reviewed": counts.get(v.id, (0, 0))[1]}
                for v in page
            ],
            **paging(len(rows), args),
        }, [scope_reference(db, user_id, "scope")] + [
            reference("vacancy", v.id, v.id, v.title) for v in page
        ]
    if name == "list_applications":
        return applications(db, user_id, args)
    if hasattr(args, "application_id"):
        app = documents.owned(db, args.application_id, user_id, staff=True)
        vacancy = dashboard.vacancy(db, user_id, app.vacancy_id)
        refs = [reference("application", app.id, vacancy.id, f"Application {app.id}")]
        auth = SimpleNamespace(user=job_store.user(db, user_id))
        if name == "get_application_attachments":
            value, attachments = assistant_attachments.listing(db, user_id, args)
            return value, [*refs, *attachments]
        if name == "get_eligibility_results":
            value = eligibility.staff(db, app.id, user_id)
            history = (value.get("history") or {}).get("items", [])
            return {**{key: val for key, val in value.items() if key != "history"},
                "history": [{key: item.get(key) for key in ("id", "sequence", "previous_submission_id", "created_at")}
                    for item in history][:10],
                "history_total": len(history)}, refs
        if name == "get_assessment_summary":
            value = assessments.listing(db, app.id, user_id, staff=True)
            # Completed built-in results are shown as charts under the answer.
            charts = [result_reference(app.id, vacancy.id, kind)
                for kind in ("disc", "iq") if value.get(f"builtin_{kind}")]
            return {"separate_from_suitability": True, **assessment_summary(value)}, [*refs, *charts]
        detail = review.view(db, auth, app.id)
        if name == "get_application_summary":
            value = {
                key: detail[key]
                for key in ["application_id", "configuration_id", "category", "technical_issue", "outdated"]
            }
            value["vacancy"] = {"id": vacancy.id, "title": vacancy.title}
            value["decision"] = current_decision(detail)
            value["calculation"] = calculation_summary(detail["calculation"])
            value["eligibility"] = eligibility_summary(detail["eligibility"])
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
                for j in store.jobs(db, vacancy.id, app.id, limit=10)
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
            sources = {s.id: s.location for s in evidence_store.sources(db, run.id)} if run else {}
            return {
                "calculation": calculation_summary(detail["calculation"], evidence=True, sources=sources),
                "screening_result_id": detail["screening_result_id"],
                "technical_issue": detail["technical_issue"],
                "outdated": detail["outdated"],
                "extraction_id": run.id if run else None,
                "document_id": run.document_id if run else None,
                **facts_summary(evidence_store.facts(db, run.id) if run else [], sources),
            }, refs
        raise jobs.JobError(422, "Unsupported read tool")
    vacancy = dashboard.vacancy(db, user_id, args.vacancy_id)
    refs = [reference("vacancy", vacancy.id, vacancy.id, vacancy.title)]
    if name == "get_processing_status":
        return {
            "items": [
                {
                    "id": j.id,
                    "application_id": j.application_id,
                    "task_type": j.task_type,
                    "status": j.status,
                    "failure_reason": jobs.FAILURE_MESSAGES.get(j.failure_code),
                    "created_at": display_datetime(j.created_at),
                }
                for j in store.jobs(db, vacancy.id)
            ],
            "limit": 20,
            "notice": "Latest 20 jobs for this vacancy, newest first.",
        }, refs
    if name == "get_vacancy_details":
        configs = vacancy_store.configurations(db, vacancy.id)
        approved = next((c for c in configs if c.status == "approved"), None)
        draft = next((c for c in configs if c.status == "draft"), None)
        questionnaire = (
            questionnaire_store.published(db, approved.id) if approved else None
        )
        return {
            "id": vacancy.id,
            "title": vacancy.title,
            "status": vacancy.status,
            "approved_configuration_id": approved.id if approved else None,
            # Unapproved work in progress; criteria, rules and questions below come from the approved version only.
            "draft": {"version": draft.version, "role": {key: getattr(draft, key) for key in
                ["title", "jd", "responsibilities", "seniority", "location", "employment_type", "work_mode"]}}
                if draft else None,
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
