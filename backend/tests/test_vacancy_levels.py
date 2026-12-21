"""One vacancy hiring several levels (e.g. Junior / Senior): level ranges, per-level scorecards and placement."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from test_auth import harness, ORIGIN  # noqa: F401
from test_vacancies import BASE, approve, brief, created, seed_scorecard
from app.agents.matching import level_context
from app.schemas.scorecard import Proposal
from app.schemas.vacancy import RoleBriefInput
from app.services import experience, matching, vacancies as service
from app.prompts.scorecard_drafting import system_prompt, synthetic_example
from app.services.drafting import missing_basics
from collections import Counter

LEVELS = [{"level": "junior", "min_years": 0, "max_years": 3, "salary_min": 3500, "salary_max": 5000},
          {"level": "senior", "min_years": 3, "max_years": None, "salary_min": 7000, "salary_max": 10000}]


def anchors():
    return [{"rating": n, "description": f"Observable evidence level {n}."} for n in range(5)]


def level_scorecard():
    """Synthetic per-level scorecard: each level's weights total 100 on their own."""
    criteria = [{"name": name, "description": "Assess demonstrated evidence.", "weight": weight, "level": level, "anchors": anchors()}
        for level, rows in {"junior": [("SQL fundamentals", "60.00"), ("Communication", "40.00")],
                            "senior": [("Strategy impact", "70.00"), ("Communication", "30.00")]}.items()
        for name, weight in rows]
    return {**brief(), "levels": LEVELS, "mandatory_rules": [], "criteria": criteria}


@pytest.mark.parametrize("levels,message", [
    ([LEVELS[0]], "at least two levels"),
    ([{**LEVELS[0], "max_years": None}, LEVELS[1]], "Fill in where Junior ends"),
    ([LEVELS[0], {**LEVELS[1], "min_years": 4}], r"Senior must start where Junior ends \(3 years\)"),
    ([LEVELS[1], LEVELS[0]], "from the most junior"),
    ([LEVELS[0], {**LEVELS[0]}], "List each level once"),
])
def test_level_ranges_must_join_up_with_no_gaps(levels, message):
    with pytest.raises(ValidationError, match=message):
        RoleBriefInput(**brief(), levels=levels)


def test_mid_is_not_a_level_and_ranges_need_an_end_above_the_start():
    with pytest.raises(ValidationError):
        RoleBriefInput(**brief(), levels=[{**LEVELS[0], "level": "mid"}, LEVELS[1]])
    with pytest.raises(ValidationError, match="must end above 2 years"):
        RoleBriefInput(**brief(), levels=[{**LEVELS[0], "min_years": 2, "max_years": 2}, LEVELS[1]])


def test_single_level_fields_follow_the_most_junior_level_and_overall_pay():
    values = service.with_levels(RoleBriefInput(**brief(), levels=LEVELS).model_dump())
    assert values["seniority"] == "junior" and values["min_experience_years"] is None
    assert (values["salary_min"], values["salary_max"]) == (3500, 10000)
    raised = service.with_levels(RoleBriefInput(**brief(), levels=[{**LEVELS[0], "min_years": 1}, LEVELS[1]]).model_dump())
    assert raised["min_experience_years"] == 1


def test_counted_years_include_internships_once_and_skip_unclear_dates():
    today = date(2026, 12, 20)
    jobs = [{"title": "Data Analyst", "start_date": "Jan 2023", "end_date": "Dec 2024"},
            {"title": "Freelance analyst", "start_date": "Jun 2024", "end_date": "Present"},  # overlaps 7 months
            {"title": "Data Intern", "start_date": "Jan 2022", "end_date": "Dec 2022"},
            {"title": "AI Development - Internship", "start_date": "2021-01", "end_date": "2021-06"},
            {"title": "Analyst", "start_date": "2019", "end_date": "2020"}]
    # 48 months of jobs (overlap counted once) plus 12 + 6 internship months.
    assert experience.counted_years(jobs, today) == 5.5
    assert experience.counted_years([{"title": "Analyst", "start_date": "03/2025", "end_date": "current"}], today) == 1.8
    assert experience.counted_years(jobs[2:], today) == 1.5
    assert experience.counted_years(jobs[4:], today) is None
    assert experience.internships(jobs, today) == [
        {"title": "Data Intern", "employer": "", "months": 12, "period": "Jan 2022 – Dec 2022"},
        {"title": "AI Development - Internship", "employer": "", "months": 6, "period": "2021-01 – 2021-06"}]
    assert experience.internships(jobs[:2] + jobs[4:], today) == []


@pytest.mark.parametrize("years,level", [(None, "junior"), (0, "junior"), (2.9, "junior"), (3, "senior"), (12, "senior")])
def test_counted_years_place_exactly_one_level(years, level):
    assert experience.place(LEVELS, years) == level


def test_lowest_level_takes_candidates_below_its_start():
    levels = [{**LEVELS[0], "min_years": 1}, LEVELS[1]]
    assert experience.place(levels, 0.5) == "junior"
    assert experience.range_text(levels[0]) == "1 to under 3 years" and experience.range_text(LEVELS[1]) == "3 years and above"


def test_proposal_weights_total_100_per_level():
    proposal = {"mandatory_rules": [], "criteria": level_scorecard()["criteria"], "assumptions": [], "unsupported_requirements": [],
                "missing_evidence_policy": "clarify_then_manual_review"}
    assert Proposal.model_validate(proposal).levels() == ["junior", "senior"]
    proposal["criteria"][0]["weight"] = "50.00"
    with pytest.raises(ValidationError, match="Weights must total exactly 100"):
        Proposal.model_validate(proposal)


def test_level_plan_uses_counted_years_unless_staff_chose_a_level():
    config = SimpleNamespace(levels=LEVELS, seniority="junior", min_experience_years=None, min_cgpa=None)
    facts = [{"category": "employment", "fields": {"title": "Analyst", "start_date": "Jan 2020", "end_date": "Present"}},
             {"category": "skills", "fields": {"name": "SQL"}}]
    automatic = matching.level_plan(SimpleNamespace(level=None, level_source=None), config, facts)
    assert automatic["level"] == "senior" and automatic["level_source"] == "experience" and automatic["min_experience_years"] == 3
    assert "levels" in automatic and all("salary_min" not in band for band in automatic["levels"])
    assert automatic["internships"] == [] and automatic["resume_checks"] == []
    chosen = matching.level_plan(SimpleNamespace(level="junior", level_source="staff"), config, facts)
    assert chosen["level"] == "junior" and chosen["level_source"] == "staff" and chosen["min_experience_years"] is None
    single = matching.level_plan(SimpleNamespace(level=None, level_source=None), SimpleNamespace(levels=[], seniority="senior", min_experience_years=2, min_cgpa=None), facts)
    assert single["seniority"] == "senior" and single["min_experience_years"] == 2
    assert [(c["check"], c["state"]) for c in single["resume_checks"]] == [("experience", "met")]
    snapshot = SimpleNamespace(level="senior", levels=automatic["levels"], experience_years=automatic["experience_years"], relevant_years=None, level_source="experience")
    assert level_context(snapshot).startswith("junior (under 3 years); senior (3 years and above). This candidate is scored as senior")


def test_multi_level_brief_saves_and_each_level_needs_its_own_scorecard(harness):
    h = harness
    vacancy, version, head = created(h)
    url = f"{BASE}/{vacancy['id']}/versions/{version['id']}"
    gap = [LEVELS[0], {**LEVELS[1], "min_years": 4}]
    assert h.client.put(url, headers=head, json={**brief(), "levels": gap, "revision": version["revision"]}).status_code == 422
    body = {**brief(), "levels": LEVELS, "posted_title": "Data Analyst ( Junior / Senior ) AI | Business Strategy",
            "ad_url": "https://my.jobstreet.com/job/1", "revision": version["revision"]}
    response = h.client.put(url, headers=head, json=body)
    assert response.status_code == 200, response.text
    saved = response.json()["versions"][0]
    assert saved["levels"] == LEVELS and saved["seniority"] == "junior" and saved["salary_max"] == 10000
    assert saved["posted_title"].startswith("Data Analyst (")

    # A single shared scorecard does not fit a multi-level vacancy.
    single = seed_scorecard(h.db, vacancy["id"], version["id"], h.users["hr"].id,
        {**brief(), "levels": LEVELS, "mandatory_rules": [], "criteria": [
            {"name": "Skill", "description": "Assess.", "weight": "100.00", "anchors": anchors()}]})["versions"][0]
    assert "Each level needs its own scorecard; generate the scorecard again" in single["scorecard_errors"]

    ready = seed_scorecard(h.db, vacancy["id"], version["id"], h.users["hr"].id, level_scorecard())["versions"][0]
    assert ready["scorecard_state"] == "ready" and not ready["approval_errors"], ready["approval_errors"]
    assert ready["level_weight_totals"] == {"junior": "100.00", "senior": "100.00"}
    assert {c["level"] for c in ready["criteria"]} == {"junior", "senior"}
    assert approve(h, vacancy, ready, head).status_code == 200

    # Pay and the advertised title are not scorecard inputs: changing them keeps the scorecard.
    draft = h.client.post(f"{BASE}/{vacancy['id']}/drafts", headers=head, json={}).json()["versions"][0]
    repriced = [{**LEVELS[0], "salary_max": 5500}, LEVELS[1]]
    kept = h.client.put(f"{BASE}/{vacancy['id']}/versions/{draft['id']}", headers=head,
        json={**body, "levels": repriced, "posted_title": "Data Analyst", "revision": draft["revision"]}).json()["versions"][0]
    assert len(kept["criteria"]) == 4
    moved = h.client.put(f"{BASE}/{vacancy['id']}/versions/{draft['id']}", headers=head,
        json={**body, "levels": [{**LEVELS[0], "max_years": 4}, {**LEVELS[1], "min_years": 4}], "revision": kept["revision"]}).json()["versions"][0]
    assert moved["criteria"] == []


def test_single_level_scorecards_cannot_carry_levels():
    data = {"levels": [], "criteria": [{"name": "Skill", "description": "Assess.", "weight": Decimal("100"), "level": "junior",
        "anchors": anchors()}]}
    assert "This scorecard was made for several levels; generate the scorecard again" in service.scorecard_errors(data)


def test_scorecard_prompt_flags_description_years_that_differ_from_levels():
    multi = system_prompt(is_external=False, multi_level=True)
    assert "brief.levels is the only source of years" in multi and "unsupported_requirements entry quoting it" in multi
    assert "only source of years" not in system_prompt(is_external=False, multi_level=False)


def test_scorecard_prompt_keeps_unsupported_requirements_to_action_items():
    prompt = system_prompt(is_external=False, multi_level=False)
    assert "Never list nice-to-have, preferred or desirable items" in prompt
    assert "Put vague, preferred, nice-to-have or unsupported requirements in" not in prompt


def test_form_drafting_needs_role_basics_first():
    assert missing_basics(RoleBriefInput(**brief())) == []
    assert missing_basics(RoleBriefInput(**{**brief(), "location": "", "seniority": ""})) == ["levels", "location"]


def test_multi_level_scorecard_example_and_prompt_do_not_mirror_levels():
    example = synthetic_example(["junior", "senior"])
    proposal = Proposal.model_validate(example)
    assert sorted(proposal.levels()) == ["junior", "senior"]
    counts = Counter(c["level"] for c in example["criteria"])
    assert counts["junior"] != counts["senior"]
    prompt = system_prompt(is_external=False, multi_level=True)
    assert "Step 1, level_plans" in prompt and "Plan every level on its own" in prompt
    # Each level's criteria follow its own plan in the example.
    plans = {plan.level: len(plan.expectations) for plan in proposal.level_plans}
    assert plans == dict(counts)
    # Senior means independent depth; people leadership is for lead and manager unless the brief asks.
    assert "Leading or mentoring\n  people is not a senior expectation" in prompt
    assert not any("mentor" in c["name"].casefold() for c in example["criteria"])
    assert len(synthetic_example()["criteria"]) == 5 and synthetic_example()["level_plans"] == []
    # 5 to 10 criteria per level, never named after the level.
    assert all(5 <= n <= 10 for n in counts.values())
    assert not any("junior" in c["name"].casefold() or "senior" in c["name"].casefold() for c in example["criteria"])
    assert "Draft 5 to 10 weighted criteria" in prompt and "Never put the level in a criterion name" in prompt
    assert "return level_plans as an empty list" in system_prompt(is_external=False, multi_level=False)


def test_scorecard_example_rules_never_state_years():
    for levels in ([], ["junior", "senior"]):
        rules = synthetic_example(levels)["mandatory_rules"]
        assert not any("year" in rule["requirement"].casefold() for rule in rules)
        assert any(" OR " in rule["requirement"] for rule in rules)  # The OR shape is still shown.
