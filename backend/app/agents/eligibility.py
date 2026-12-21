"""Deterministic candidate-reported eligibility. No LLM, scores or hiring decisions."""
from collections import Counter

ANSWER_STATES={"yes":"met","no":"not_met","need_to_discuss":"unknown",None:"unknown"}

def evaluate(rules,items,answers,*,available=True,published=True,consistent=True,notes=None):
    """Met / not met come from the Yes / No / Need to discuss answers only. A candidate's optional note is
    carried to HR beside its answer and never changes the outcome."""
    notes=notes or {}
    rows=[]
    for rule in rules:
        group=[item for item in items if item["rule_id"]==rule["rule_id"]]
        questions=sorted([item for item in group if item["kind"]=="question"],key=lambda item:item["position"])
        reason=None
        if not consistent:reason="configuration_mismatch"
        elif not available:reason="configuration_unavailable"
        elif not published:reason="unpublished_questionnaire"
        elif any(item["kind"]=="review_flag" for item in group):reason="manual_review_required"
        elif not questions:reason="missing_question"
        elif (len(questions)>5 or {item["combination"] for item in questions} not in ({"all"},{"any"})
              or [item["position"] for item in questions]!=list(range(1,len(questions)+1))
              or len({" ".join(item["question"].casefold().split()) for item in questions})!=len(questions)):
            reason="invalid_question_group"
        policy=questions[0]["combination"] if questions else None
        values=[answers.get(item["id"]) for item in questions]
        state="unknown"
        if reason is None:
            if policy=="all" and "no" in values:state,reason="not_met","condition_declined"
            elif policy=="any" and "yes" in values:state,reason="met","alternative_confirmed"
            elif policy=="all" and all(value=="yes" for value in values):state,reason="met","all_conditions_confirmed"
            elif policy=="any" and all(value=="no" for value in values):state,reason="not_met","all_alternatives_declined"
            else:reason="needs_discussion" if "need_to_discuss" in values else "unanswered"
        rows.append({"rule_id":rule["rule_id"],"name":rule["name"],"requirement":rule["requirement"],
            "state":state,"reason":reason,"combination":policy,
            "questions":[{"question_id":item["id"],"question":item["question"],"position":item["position"],
                "answer":answers.get(item["id"]),"note":notes.get(item["id"]),
                "condition_state":ANSWER_STATES.get(answers.get(item["id"]),"unknown")} for item in questions]})
    counts=Counter(row["state"] for row in rows)
    state=("no_mandatory_checks" if not rows else "not_met" if counts["not_met"] else "unknown" if counts["unknown"] else "met")
    return {"state":state,"counts":{key:counts[key] for key in ("met","not_met","unknown")},"rules":rows,
        "basis":"candidate_reported","notice":"Candidate-reported confirmations, not independently verified facts. No automatic hiring decision. Unclear resume evidence requires manual HR review."}
