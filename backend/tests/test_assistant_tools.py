"""Staff assistant read tools answer cross-vacancy questions in one call and never shorten a page."""
import pytest
from test_auth import harness  # noqa: F401
from app.models import VacancyAssignment
from app.schemas.assistant import ApplicationListInput, VacancyListInput
from app.services import assistant_reads, jobs
from app.services.assistant import bounded, MAX_LIST_ITEMS
from app.tools.staff_reads import CONTRACTS


def listing(h, **args):
    return assistant_reads.read(h.db, h.users["hr"].id, "list_applications", ApplicationListInput(**args))


def test_omitting_vacancy_lists_every_assigned_vacancy_in_one_call(harness):
    h = harness
    value, refs = listing(h)
    mine = {h.applications["bob"].id, h.applications["carol_same_vacancy"].id}
    assert value["scope"] == "all_assigned_vacancies" and value["vacancies_searched"] == 1
    assert {row["application_id"] for row in value["items"]} == mine  # Unassigned vacancy stays hidden.
    row = value["items"][0]
    assert row["vacancy_title"] == "Backend developer" and row["decision"] == "not_reviewed"
    assert row["recommendation"] == "processing_issue" and row["rubric_points"] is None
    assert refs[0]["id"] == "scope:self" and {ref["id"] for ref in refs} >= {f"application:{i}" for i in mine}
    h.db.add(VacancyAssignment(user_id=h.users["hr"].id, vacancy_id=h.vacancies[1].id)); h.db.commit()
    value, refs = listing(h, decision="not_reviewed")
    assert value["vacancies_searched"] == 2 and value["total"] == 3
    assert {row["vacancy_title"] for row in value["items"]} == {"Backend developer", "Product designer"}
    assert {"vacancy:%d" % v.id for v in h.vacancies} <= {ref["id"] for ref in refs}
    assert listing(h, decision="shortlist")[0]["total"] == 0
    one, refs = listing(h, vacancy_id=h.vacancies[1].id)
    assert one["scope"] == "one_vacancy" and [row["application_id"] for row in one["items"]] == [h.applications["carol"].id]


def test_pages_report_has_more_and_next_offset(harness):
    h = harness
    h.db.add(VacancyAssignment(user_id=h.users["hr"].id, vacancy_id=h.vacancies[1].id)); h.db.commit()
    first, _ = listing(h, limit=2)
    assert first["total"] == 3 and len(first["items"]) == 2 and (first["has_more"], first["next_offset"]) == (True, 2)
    last, _ = listing(h, limit=2, offset=2)
    assert len(last["items"]) == 1 and (last["has_more"], last["next_offset"]) == (False, None)
    seen = [row["application_id"] for row in first["items"] + last["items"]]
    assert len(set(seen)) == 3


def test_vacancy_list_counts_applications_and_unreviewed(harness):
    h = harness
    value, _ = assistant_reads.read(h.db, h.users["hr"].id, "list_my_vacancies", VacancyListInput())
    assert value["limit"] == 25 and value["has_more"] is False
    assert value["items"] == [{"id": h.vacancies[0].id, "title": "Backend developer", "status": h.vacancies[0].status,
        "applications": 2, "not_reviewed": 2}]


def test_an_unassigned_vacancy_is_refused(harness):
    h = harness
    with pytest.raises(jobs.JobError) as refused:
        listing(h, vacancy_id=h.vacancies[1].id)
    assert refused.value.status == 404


def test_results_keep_a_full_page_and_tools_describe_the_all_vacancy_mode():
    assert MAX_LIST_ITEMS == 25 and ApplicationListInput().vacancy_id is None
    assert bounded(list(range(25))) == list(range(25))
    assert bounded(list(range(30)))[-1] == {"truncated": True} and len(bounded(list(range(30)))) == 26
    assert "Omit vacancy_id" in CONTRACTS["list_applications"][1]
    assert "vacancy_id" not in CONTRACTS["list_applications"][0].model_json_schema().get("required", [])


def test_tool_arguments_never_use_json_schema_keyword_names():
    """A property named like a schema keyword (e.g. "title") made the provider return no completion."""
    from app.tools.staff_actions import ACTION_CONTRACTS
    reserved = {"title", "type", "description", "default", "format", "required", "properties", "items", "enum",
        "pattern", "minimum", "maximum", "anyOf", "allOf", "oneOf", "examples"}
    for name, (model, _) in {**CONTRACTS, **ACTION_CONTRACTS}.items():
        clash = reserved & set(model.model_json_schema().get("properties", {}))
        assert not clash, f"{name} uses schema keyword argument names {clash}"
